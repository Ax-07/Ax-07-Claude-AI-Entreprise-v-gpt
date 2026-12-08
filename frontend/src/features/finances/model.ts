import {record,validId} from '../missions/model.ts';
export const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
const pos=(v:unknown):v is number=>finite(v)&&v>=0;
const int=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v);
const count=(v:unknown):v is number=>int(v)&&v>=0;
const text=(v:unknown):v is string=>typeof v==='string';
const nullableText=(v:unknown):v is string|null=>v===null||text(v);
const nullableNum=(v:unknown):v is number|null=>v===null||finite(v);
function list<T>(v:unknown,parse:(r:unknown)=>T|null):T[]|null{if(!Array.isArray(v))return null;const rows=v.map(parse);return rows.some(r=>r===null)?null:rows as T[];}
const date=(v:unknown):v is string=>text(v)&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
export const validYear=(v:unknown):v is number=>int(v)&&v>=2000&&v<=2100;
export type Day={day:string;usd:number;searches:number};
export type AgentCost={agent:string;usd:number;input_tokens:number;output_tokens:number};
export type MissionCost={kind:'objectif'|'commande';id:number;title:string;state:string;tasks:number;cost_usd:number;cost_eur:number;test:boolean;revenue_eur?:number;margin_eur?:number;simulated_revenue_eur?:number;simulated_margin_eur?:number};
export type Costs={days:Day[];by_agent:AgentCost[];by_mission:MissionCost[];usd_to_eur:number;outside_missions_month_usd:number};
export function parseCosts(x:unknown):Costs|null{
  if(!record(x)||!pos(x.usd_to_eur)||!pos(x.outside_missions_month_usd))return null;
  const days=list(x.days,r=>record(r)&&date(r.day)&&pos(r.usd)&&count(r.searches)?{day:r.day,usd:r.usd,searches:r.searches}:null);
  const agents=list(x.by_agent,r=>record(r)&&text(r.agent)&&pos(r.usd)&&count(r.input_tokens)&&count(r.output_tokens)?{agent:r.agent,usd:r.usd,input_tokens:r.input_tokens,output_tokens:r.output_tokens}:null);
  const missions=list(x.by_mission,(r):MissionCost|null=>{
    if(!record(r)||(r.kind!=='objectif'&&r.kind!=='commande')||!validId(r.id)||!text(r.title)||!text(r.state)||!count(r.tasks)||!pos(r.cost_usd)||!pos(r.cost_eur)||typeof r.test!=='boolean')return null;
    const keys=['revenue_eur','margin_eur','simulated_revenue_eur','simulated_margin_eur'] as const;
    if(keys.some(k=>r[k]!==undefined&&!finite(r[k]))||r.test&&(r.revenue_eur!==undefined||r.margin_eur!==undefined)||!r.test&&(r.simulated_revenue_eur!==undefined||r.simulated_margin_eur!==undefined))return null;
    const m:MissionCost={kind:r.kind,id:r.id,title:r.title,state:r.state,tasks:r.tasks,cost_usd:r.cost_usd,cost_eur:r.cost_eur,test:r.test};
    for(const k of keys)if(finite(r[k]))m[k]=r[k];return m;
  });
  if(!days||days.length>14||days.some((d,i)=>i>0&&d.day<=days[i-1].day)||!agents||!missions||new Set(missions.map(m=>m.kind+':'+m.id)).size!==missions.length)return null;
  return {days,by_agent:agents,by_mission:missions,usd_to_eur:x.usd_to_eur,outside_missions_month_usd:x.outside_missions_month_usd};
}
export type Month={month:string;invoices_cents:number;stripe_cents:number;tax_cents:number;count:number;net_cents:number;social_cents:number};
export type Quarter={quarter:string;net_cents:number;social_cents:number};
export type Receipt={date:string;kind:'encaissement'|'remboursement';piece:string;origin:string;method:string|null;amount_cents:number;net_cents:number;tax_cents:number};
export type Receipts={year:number;social_rate:number;months:Month[];quarters:Quarter[];entries:Receipt[];net_cents:number;social_cents:number;invoices_cents:number;stripe_cents:number;vat_exempt:boolean;vat_threshold_eur:number;vat_threshold_major_eur:number;alert:string|null;note:string};
export function parseReceipts(x:unknown,year?:number):Receipts|null{
  if(!record(x)||!validYear(x.year)||(year!==undefined&&x.year!==year)||!pos(x.social_rate)||!int(x.net_cents)||!count(x.social_cents)||!int(x.invoices_cents)||!count(x.stripe_cents)||typeof x.vat_exempt!=='boolean'||!count(x.vat_threshold_eur)||!count(x.vat_threshold_major_eur)||!nullableText(x.alert)||!text(x.note))return null;
  const months=list(x.months,r=>record(r)&&text(r.month)&&int(r.invoices_cents)&&count(r.stripe_cents)&&int(r.tax_cents)&&count(r.count)&&int(r.net_cents)&&count(r.social_cents)&&r.net_cents===r.invoices_cents+r.stripe_cents?{month:r.month,invoices_cents:r.invoices_cents,stripe_cents:r.stripe_cents,tax_cents:r.tax_cents,count:r.count,net_cents:r.net_cents,social_cents:r.social_cents}:null);
  const quarters=list(x.quarters,r=>record(r)&&text(r.quarter)&&int(r.net_cents)&&count(r.social_cents)?{quarter:r.quarter,net_cents:r.net_cents,social_cents:r.social_cents}:null);
  const entries=list(x.entries,(r):Receipt|null=>record(r)&&date(r.date)&&r.date.startsWith(String(x.year)+'-')&&(r.kind==='encaissement'||r.kind==='remboursement')&&text(r.piece)&&text(r.origin)&&nullableText(r.method)&&int(r.amount_cents)&&int(r.net_cents)&&int(r.tax_cents)&&r.net_cents+r.tax_cents===r.amount_cents?{date:r.date,kind:r.kind,piece:r.piece,origin:r.origin,method:r.method,amount_cents:r.amount_cents,net_cents:r.net_cents,tax_cents:r.tax_cents}:null);
  if(!months||months.length!==12||months.some((m,i)=>m.month!==x.year+'-'+String(i+1).padStart(2,'0'))||!quarters||quarters.length!==4||quarters.some((q,i)=>q.quarter!=='T'+(i+1)||q.net_cents!==months.slice(i*3,i*3+3).reduce((s,m)=>s+m.net_cents,0))||!entries||months.reduce((s,m)=>s+m.net_cents,0)!==x.net_cents||months.reduce((s,m)=>s+m.invoices_cents,0)!==x.invoices_cents||months.reduce((s,m)=>s+m.stripe_cents,0)!==x.stripe_cents)return null;
  return {year:x.year,social_rate:x.social_rate,months,quarters,entries,net_cents:x.net_cents,social_cents:x.social_cents,invoices_cents:x.invoices_cents,stripe_cents:x.stripe_cents,vat_exempt:x.vat_exempt,vat_threshold_eur:x.vat_threshold_eur,vat_threshold_major_eur:x.vat_threshold_major_eur,alert:x.alert,note:x.note};
}
export type OfferReport={offer:string;status:string;sales:number;test_orders:number;revenue:number;api_per_order_eur:number|null;net:number;margin_pct:number|null;avg_delivery_h:number|null;promised_h:number;late:number;satisfied:number;unsatisfied:number;prospects:number;response_pct:number|null;clients:number};
export type Report={month:string;offers:OfferReport[];revenue:number;api_month_eur:number;net_after_all_api:number;generated_at:string};
export function parseReport(x:unknown):Report|null{
  if(!record(x)||!text(x.month)||!/^\d{4}-(0[1-9]|1[0-2])$/.test(x.month)||!finite(x.revenue)||!pos(x.api_month_eur)||!finite(x.net_after_all_api)||!text(x.generated_at))return null;
  const offers=list(x.offers,(r):OfferReport|null=>{
    if(!record(r)||!text(r.offer)||!text(r.status)||!count(r.sales)||!count(r.test_orders)||!finite(r.revenue)||!nullableNum(r.api_per_order_eur)||!finite(r.net)||!nullableNum(r.margin_pct)||!nullableNum(r.avg_delivery_h)||!finite(r.promised_h)||!count(r.late)||!count(r.satisfied)||!count(r.unsatisfied)||!count(r.prospects)||!nullableNum(r.response_pct)||!count(r.clients))return null;
    return {offer:r.offer,status:r.status,sales:r.sales,test_orders:r.test_orders,revenue:r.revenue,api_per_order_eur:r.api_per_order_eur,net:r.net,margin_pct:r.margin_pct,avg_delivery_h:r.avg_delivery_h,promised_h:r.promised_h,late:r.late,satisfied:r.satisfied,unsatisfied:r.unsatisfied,prospects:r.prospects,response_pct:r.response_pct,clients:r.clients};
  });return offers?{month:x.month,offers,revenue:x.revenue,api_month_eur:x.api_month_eur,net_after_all_api:x.net_after_all_api,generated_at:x.generated_at}:null;
}
export type ActivityCost={id:string|null;name:string;description:string;status:string;cost_month:number;cost_total:number;revenue_month:number;tasks_done:number;tasks_open:number};
export const parseActivities=(x:unknown)=>list(x,(r):ActivityCost|null=>record(r)&&nullableText(r.id)&&text(r.name)&&text(r.description)&&text(r.status)&&pos(r.cost_month)&&pos(r.cost_total)&&finite(r.revenue_month)&&count(r.tasks_done)&&count(r.tasks_open)?{id:r.id,name:r.name,description:r.description,status:r.status,cost_month:r.cost_month,cost_total:r.cost_total,revenue_month:r.revenue_month,tasks_done:r.tasks_done,tasks_open:r.tasks_open}:null);
export type Uncertain={reservation_id:number;agent:string;task_id:number|null;model:string;reserved_usd:number;state:'active'|'uncertain';updated_at:string;reserved_searches:number|null;task_title:string|null;task_status:string|null};
export function parseUncertain(x:unknown):Uncertain[]|null{
  if(!record(x))return null;
  const rows=list(x.items,(r):Uncertain|null=>record(r)&&validId(r.reservation_id)&&text(r.agent)&&(r.task_id===null||validId(r.task_id))&&text(r.model)&&pos(r.reserved_usd)&&(r.state==='active'||r.state==='uncertain')&&text(r.updated_at)&&(r.reserved_searches===null||count(r.reserved_searches))&&nullableText(r.task_title)&&nullableText(r.task_status)?{reservation_id:r.reservation_id,agent:r.agent,task_id:r.task_id,model:r.model,reserved_usd:r.reserved_usd,state:r.state,updated_at:r.updated_at,reserved_searches:r.reserved_searches,task_title:r.task_title,task_status:r.task_status}:null);
  return rows&&new Set(rows.map(r=>r.reservation_id)).size===rows.length?rows:null;
}
export type Reconcile={id:number;usd:string;searches:number;confirm:true};
export type Intent={reviewed:Uncertain;command:Reconcile};
export function prepareReconcile(r:Uncertain,usd:string,searches:string):Intent{
  const amount=usd.trim().replace(',','.'),s=searches.trim();
  if(!/^\d{1,4}(\.\d{1,6})?$/.test(amount)||!/^\d{1,4}$/.test(s)||Number(s)>1000)throw new Error('Montant vérifié en dollars (6 décimales maximum) et nombre vérifié de recherches (0 à 1000) requis.');
  return {reviewed:r,command:{id:r.reservation_id,usd:amount,searches:Number(s),confirm:true}};
}
export function matches(r:Uncertain,i:Intent){try{return JSON.stringify(r)===JSON.stringify(i.reviewed)&&JSON.stringify(prepareReconcile(r,i.command.usd,String(i.command.searches)).command)===JSON.stringify(i.command);}catch{return false;}}
export const euros=(n:number)=>n.toLocaleString('fr-FR',{style:'currency',currency:'EUR'});
export const cents=(n:number)=>euros(n/100);
export const usd=(n:number)=>n.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:6})+' $';
export const percent=(n:number|null)=>n===null?'—':n.toLocaleString('fr-FR',{maximumFractionDigits:2})+' %';
