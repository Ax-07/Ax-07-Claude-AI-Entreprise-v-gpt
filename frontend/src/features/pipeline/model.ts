import {record,validId} from '../missions/model.ts';
export type Stage={id:number;name:string;kind:'open'|'won'|'lost';probability:number;archived:boolean};
export type Fields={title:string;agent:string;amount_cents:number;close_on:string;priority:number;next_action:string;notes:string};
export type Reminder={id:number;label:string;due_on:string;state:'pending'|'done'|'cancelled'};
export type Quote={id:number;number:string;state:string;total_cents:number};
export type Opportunity=Fields&{id:number;revision:number;stage_id:number;contact_id:number;email:string;contact_archived:boolean;opposed:boolean;loss_reason:string;reminders:Reminder[];quotes:Quote[]};
export type Horizon={key:string;label:string;count:number;amount_cents:number;weighted_cents:number};
export type Board={revision:number;today:string;agents:string[];stages:Stage[];opportunities:Opportunity[];stats:{open_cents:number;weighted_cents:number;won_cents:number;open:number;won:number;lost:number;due:number};horizons:Horizon[];quoteRate:number|null;pendingQuotes:number};
const integer=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=0;
const texts=(x:Record<string,unknown>,keys:string[])=>keys.every(k=>typeof x[k]==='string');
const bool=(x:unknown)=>x===0||x===1||x===false||x===true;
function date(x:unknown,optional=false):x is string{return typeof x==='string'&&(optional&&x===''||/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x);}
function parseStage(x:unknown):Stage|null{
  if(!record(x)||!validId(x.id)||typeof x.name!=='string'||!['open','won','lost'].includes(String(x.kind))||!integer(x.probability)||x.probability>100||!bool(x.archived))return null;
  return {id:x.id,name:x.name,kind:x.kind as Stage['kind'],probability:x.probability,archived:!!x.archived};
}
function parseOpportunity(x:unknown):Opportunity|null{
  if(!record(x)||!['id','revision','stage_id','contact_id'].every(k=>validId(x[k]))||!texts(x,['title','agent','next_action','notes','email','loss_reason'])||
    !integer(x.amount_cents)||x.amount_cents>100000000000||!integer(x.priority)||x.priority<1||x.priority>5||!date(x.close_on,true)||!bool(x.opposed)||!bool(x.contact_archived)||
    !Array.isArray(x.reminders)||!x.reminders.every(r=>record(r)&&validId(r.id)&&typeof r.label==='string'&&date(r.due_on)&&['pending','done','cancelled'].includes(String(r.state)))||
    !Array.isArray(x.quotes)||!x.quotes.every(q=>record(q)&&validId(q.id)&&texts(q,['number','state'])&&integer(q.total_cents)))return null;
  const r=x as unknown as Opportunity;
  return {id:r.id,revision:r.revision,stage_id:r.stage_id,contact_id:r.contact_id,title:r.title,agent:r.agent,amount_cents:r.amount_cents,close_on:r.close_on,priority:r.priority,next_action:r.next_action,notes:r.notes,email:r.email,opposed:!!r.opposed,contact_archived:!!r.contact_archived,loss_reason:r.loss_reason,reminders:r.reminders.map(({id,label,due_on,state})=>({id,label,due_on,state})),quotes:r.quotes.map(({id,number,state,total_cents})=>({id,number,state,total_cents}))};
}
export function parseBoard(x:unknown):Board|null{
  if(!record(x)||x.mode!=='owner'||x.currency!=='EUR'||x.authorization!==false||!validId(x.revision)||!date(x.today)||!Array.isArray(x.stages)||!Array.isArray(x.opportunities)||
    !Array.isArray(x.agents)||!x.agents.every(a=>typeof a==='string')||!record(x.stats)||!['open_cents','weighted_cents','won_cents','open','won','lost','due'].every(k=>integer((x.stats as Record<string,unknown>)[k]))||
    !record(x.analytics)||!Array.isArray(x.analytics.horizons)||!x.analytics.horizons.every(h=>record(h)&&texts(h,['key','label'])&&['count','amount_cents','weighted_cents'].every(k=>integer(h[k])))||
    !record(x.quotes)||!integer(x.quotes.pending_cents)||!(x.quotes.accepted_rate_bps===null||integer(x.quotes.accepted_rate_bps)&&x.quotes.accepted_rate_bps<=10000))return null;
  const stages=x.stages.map(parseStage),opps=x.opportunities.map(parseOpportunity);
  if(stages.some(s=>!s)||opps.some(o=>!o))return null;
  const ss=stages as Stage[],oo=opps as Opportunity[];
  if(new Set(ss.map(s=>s.id)).size!==ss.length||new Set(oo.map(o=>o.id)).size!==oo.length||oo.some(o=>!ss.some(s=>s.id===o.stage_id&&!s.archived)))return null;
  const stats=x.stats as Board['stats'];
  return {revision:x.revision,today:x.today,agents:[...x.agents],stages:ss,opportunities:oo,stats:{open_cents:stats.open_cents,weighted_cents:stats.weighted_cents,won_cents:stats.won_cents,open:stats.open,won:stats.won,lost:stats.lost,due:stats.due},
    horizons:(x.analytics.horizons as Horizon[]).map(({key,label,count,amount_cents,weighted_cents})=>({key,label,count,amount_cents,weighted_cents})),quoteRate:x.quotes.accepted_rate_bps,pendingQuotes:x.quotes.pending_cents};
}
export const money=(cents:number)=>(cents/100).toLocaleString('fr-FR',{style:'currency',currency:'EUR'});
function clean(s:string,max:number,required=false){if(typeof s!=='string'||[...s].length>max||/[\p{Cc}\p{Cf}]/u.test(s)||required&&!s.trim())throw new Error('Champ obligatoire, invalide ou trop long.');return s.trim();}
export function parseEuros(input:string):number{
  const match=/^(\d+)(?:[.,](\d{1,2}))?$/.exec(input.trim());if(!match)throw new Error('Montant en euros invalide.');
  const cents=Number(match[1])*100+Number((match[2]??'').padEnd(2,'0'));if(!Number.isSafeInteger(cents)||cents>100000000000)throw new Error('Montant hors limite.');return cents;
}
export function validateFields(f:Fields,b:Board):Fields{
  if(!integer(f.amount_cents)||f.amount_cents>100000000000||!integer(f.priority)||f.priority<1||f.priority>5||!date(f.close_on,true)||!(f.agent===''||b.agents.includes(f.agent)))throw new Error('Montant, agent, date ou priorité invalide.');
  return {title:clean(f.title,160,true),agent:f.agent,amount_cents:f.amount_cents,close_on:f.close_on,priority:f.priority,next_action:clean(f.next_action,300),notes:clean(f.notes,2000)};
}
export type Command=
  |{action:'pipeline_create';email:string;stage_id:number;board_revision:number;fields:Fields}
  |{action:'pipeline_update';id:number;revision:number;fields:Fields}
  |{action:'pipeline_move';id:number;revision:number;stage_id:number;board_revision:number;loss_reason:string}
  |{action:'pipeline_reminder';id:number;revision:number;label:string;due_on:string}
  |{action:'pipeline_resolve';id:number;revision:number;reminder_id:number;state:'done'|'cancelled'};
export function stageTargets(b:Board,o:Opportunity){const source=b.stages.find(s=>s.id===o.stage_id);return source?.kind==='open'?b.stages.filter(s=>!s.archived&&s.id!==source.id&&s.kind!=='won'&&(s.kind!=='lost'||!o.reminders.some(r=>r.state==='pending'))):[];}
export function prepareMove(b:Board,o:Opportunity,target:number,reason:string):Command{
  const s=stageTargets(b,o).find(s=>s.id===target);if(!s)throw new Error('Transition interdite. Une vente gagnée nécessite un devis accepté ; les rappels doivent être résolus avant une perte.');
  return {action:'pipeline_move',id:o.id,revision:o.revision,stage_id:s.id,board_revision:b.revision,loss_reason:s.kind==='lost'?clean(reason,500,true):''};
}
export function validateCommand(b:Board,c:Command):Command{
  if(c.action==='pipeline_create'){
    if(c.board_revision!==b.revision||!b.stages.some(s=>s.id===c.stage_id&&!s.archived&&s.kind==='open'))throw new Error('Configuration modifiée ou étape invalide.');
    const email=clean(c.email,254,true).toLowerCase();if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email))throw new Error('Email CRM invalide.');
    return {...c,email,fields:validateFields(c.fields,b)};
  }
  const o=b.opportunities.find(o=>o.id===c.id&&o.revision===c.revision);
  if(!o)throw new Error('Opportunité modifiée : relis le tableau.');
  if(c.action==='pipeline_move'){if(c.board_revision!==b.revision)throw new Error('Configuration modifiée.');return prepareMove(b,o,c.stage_id,c.loss_reason);}
  if(c.action==='pipeline_resolve'){
    if(!o.reminders.some(r=>r.id===c.reminder_id&&r.state==='pending')||!['done','cancelled'].includes(c.state))throw new Error('Rappel indisponible.');return c;
  }
  if(b.stages.find(s=>s.id===o.stage_id)?.kind!=='open')throw new Error('Opportunité clôturée.');
  if(c.action==='pipeline_update')return {...c,fields:validateFields(c.fields,b)};
  if(c.action==='pipeline_reminder'&&date(c.due_on)&&o.reminders.length<100)return {...c,label:clean(c.label,200,true)};
  throw new Error('Commande invalide.');
}
export const commandLabels:Record<Command['action'],string>={pipeline_create:'Créer une opportunité',pipeline_update:'Enregistrer les modifications',pipeline_move:'Déplacer l’opportunité',pipeline_reminder:'Créer le rappel',pipeline_resolve:'Résoudre le rappel'};
export const affectedKeys=[['pipeline'],['crm'],['commercial'],['status']] as const;
