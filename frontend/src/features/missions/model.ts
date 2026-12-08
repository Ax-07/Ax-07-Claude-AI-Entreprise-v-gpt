import type { MissionRef } from '../../components/layout/navigation.ts';

export type Mission = MissionRef & {
  title:string; text:string; activity:string|null; state:string; status:string;
  declared_done:boolean; archived:boolean; to_check:boolean; pm:boolean; test:boolean;
  counts:Record<string,number>; total:number; progress:number; cost_usd:number;
  issues:string[]; waiting:number[]; owner_check:string|null; owner_note:string|null;
  last_activity:string|null; checked_at:string|null; pm_summary:string|null;
  customer_name:string|null; customer_email:string|null; amount:number|null; currency:string|null;
  due_at:string|null; delivered_at:string|null; feedback:string|null; satisfied:number|null; aftercare_at:string|null;
};
export type MissionTask = {id:number;parent_id:number|null;title:string;agent:string;status:string;outcome:string|null;result:string;cost_usd:number};
export type MissionDecision = {id:number;agent:string;action:string;status:string;created_at:string;decided_at:string|null;result:string|null};
export type MissionEvent = {ts:string;agent:string;kind:string;message:string;task_id:number};
export type MissionDetail = Mission & {tasks:MissionTask[];decisions:MissionDecision[];events:MissionEvent[]};
export type Objective = {id:number;text:string;status:string;activity:string|null;tasks_total:number;tasks_done:number;owner_check:string|null};
export type Activity = {id:string|null;name:string};

export function record(x:unknown): x is Record<string,unknown> {return typeof x==='object'&&x!==null&&!Array.isArray(x);}
function text(x:unknown):x is string{return typeof x==='string';}
function number(x:unknown):x is number{return typeof x==='number'&&Number.isFinite(x);}
function count(x:unknown):x is number{return number(x)&&Number.isSafeInteger(x)&&x>=0;}
export function validId(x:unknown):x is number{return count(x)&&x>0;}
function nullableText(x:unknown):x is string|null{return x===null||text(x);}
function optionalText(x:unknown):boolean{return x===undefined||nullableText(x);}
function optionalDate(x:unknown):boolean{return x===undefined||x===null||(text(x)&&Number.isFinite(Date.parse(x)));}
function fields(x:Record<string,unknown>,keys:string[],check:(v:unknown)=>boolean){return keys.every(k=>check(x[k]));}
function arr(x:unknown,check:(v:unknown)=>boolean):boolean{return Array.isArray(x)&&x.every(check);}
function nullable(x:unknown):string|null{return text(x)?x:null;}
function unique<T>(xs:T[],key:(v:T)=>string|number){return new Set(xs.map(key)).size===xs.length;}
export function missionKey(ref:MissionRef){return ref.kind+':'+ref.id;}
export function parseMission(x:unknown):Mission|null{
  if(!record(x)||!validId(x.id)||(x.kind!=='objectif'&&x.kind!=='commande')||
    !fields(x,['title','text','state','status'],text)||
    !fields(x,['activity','owner_check','owner_note','pm_summary','customer_name','customer_email','currency','feedback'],optionalText)||
    !fields(x,['last_activity','checked_at','due_at','delivered_at','aftercare_at'],optionalDate)||
    !fields(x,['declared_done','archived','to_check','pm'],v=>typeof v==='boolean')||
    !(x.test===undefined||typeof x.test==='boolean')||!count(x.total)||!count(x.progress)||x.progress>100||
    !number(x.cost_usd)||x.cost_usd<0||!record(x.counts)||!Object.values(x.counts).every(count)||
    !fields(x.counts,['pending','running','blocked','done','failed'],count)||
    !arr(x.issues,text)||!arr(x.waiting,validId)||
    !(x.amount==null||number(x.amount))||!(x.satisfied==null||x.satisfied===0||x.satisfied===1))return null;
  const m=x as unknown as Mission;
  return {kind:m.kind,id:m.id,title:m.title,text:m.text,activity:nullable(m.activity),state:m.state,status:m.status,
    declared_done:m.declared_done,archived:m.archived,to_check:m.to_check,pm:m.pm,test:m.test===true,
    counts:m.counts,total:m.total,progress:m.progress,cost_usd:m.cost_usd,issues:m.issues,waiting:m.waiting,
    owner_check:nullable(m.owner_check),owner_note:nullable(m.owner_note),last_activity:nullable(m.last_activity),
    checked_at:nullable(m.checked_at),pm_summary:nullable(m.pm_summary),customer_name:nullable(m.customer_name),
    customer_email:nullable(m.customer_email),amount:m.amount??null,currency:nullable(m.currency),due_at:nullable(m.due_at),
    delivered_at:nullable(m.delivered_at),feedback:nullable(m.feedback),satisfied:m.satisfied??null,aftercare_at:nullable(m.aftercare_at)};
}
export function parseMissions(value:unknown):Mission[]|null{
  if(!Array.isArray(value))return null;
  const rows=value.map(parseMission);
  if(rows.some(x=>x===null))return null;
  const valid=rows as Mission[];
  return unique(valid,missionKey)?valid:null;
}
export function parseMissionDetail(x:unknown,ref:MissionRef):MissionDetail|null{
  const m=parseMission(x);
  if(!m||m.kind!==ref.kind||m.id!==ref.id||!record(x)||!Array.isArray(x.tasks)||!Array.isArray(x.decisions)||!Array.isArray(x.events))return null;
  if(!x.tasks.every(t=>record(t)&&validId(t.id)&&(t.parent_id===null||validId(t.parent_id))&&fields(t,['title','agent','status','result'],text)&&nullableText(t.outcome)&&number(t.cost_usd)&&t.cost_usd>=0)||
    !x.decisions.every(d=>record(d)&&validId(d.id)&&fields(d,['agent','action','status','created_at'],text)&&optionalDate(d.created_at)&&optionalDate(d.decided_at)&&nullableText(d.result))||
    !x.events.every(e=>record(e)&&validId(e.task_id)&&fields(e,['ts','agent','kind','message'],text)&&optionalDate(e.ts)))return null;
  const d=x as unknown as MissionDetail;
  if(!unique(d.tasks,t=>t.id)||!unique(d.decisions,a=>a.id))return null;
  return {...m,tasks:d.tasks.map(t=>({id:t.id,parent_id:t.parent_id,title:t.title,agent:t.agent,status:t.status,outcome:t.outcome,result:t.result,cost_usd:t.cost_usd})),
    decisions:d.decisions.map(a=>({id:a.id,agent:a.agent,action:a.action,status:a.status,created_at:a.created_at,decided_at:a.decided_at??null,result:a.result})),
    events:d.events.map(e=>({ts:e.ts,agent:e.agent,kind:e.kind,message:e.message,task_id:e.task_id}))};
}
export function parseObjectives(x:unknown):Objective[]|null{
  if(!Array.isArray(x)||!x.every(o=>record(o)&&validId(o.id)&&text(o.text)&&text(o.status)&&nullableText(o.activity)&&nullableText(o.owner_check)&&count(o.tasks_total)&&count(o.tasks_done)))return null;
  const rows=(x as Objective[]).map(o=>({id:o.id,text:o.text,status:o.status,activity:o.activity,owner_check:o.owner_check,tasks_total:o.tasks_total,tasks_done:o.tasks_done}));
  return unique(rows,o=>o.id)?rows:null;
}
export function parseActivities(x:unknown):Activity[]|null{
  if(!Array.isArray(x)||!x.every(a=>record(a)&&nullableText(a.id)&&text(a.name)))return null;
  const rows=(x as Activity[]).map(a=>({id:a.id,name:a.name}));
  return unique(rows,a=>a.id??'')?rows:null;
}
export const missionFilters={open:'En cours',todo:'À vérifier',issues:'Anomalies',all:'Toutes',archived:'Archivées'} as const;
export type MissionFilter=keyof typeof missionFilters;
export function matchesMission(m:Mission,filter:MissionFilter):boolean{
  switch(filter){
    case 'open':return !m.archived&&!m.declared_done&&m.status!=='paused';
    case 'todo':return m.to_check;
    case 'issues':return m.issues.length>0;
    case 'all':return !m.archived;
    case 'archived':return m.archived;
  }
}
function normalize(s:string){return s.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLocaleLowerCase('fr');}
export function filterMissions(rows:Mission[],filter:MissionFilter,query:string,kind:'all'|MissionRef['kind']){
  const q=normalize(query.trim());
  return rows.filter(m=>matchesMission(m,filter)&&(kind==='all'||m.kind===kind)&&normalize([m.id,m.title,m.text,m.activity,m.customer_name,m.customer_email].join(' ')).includes(q));
}
export function filterObjectives(rows:Objective[],query:string,status:string,activity:string){
  const q=normalize(query.trim());
  return rows.filter(o=>(status==='all'||o.status===status)&&(activity==='all'||(o.activity??'')===activity)&&normalize(o.id+' '+o.text).includes(q));
}
export function ownerLabel(value:string|null){return value==='ok'?'Vérifiée':value==='issue'?'À reprendre':value==='archived'?'Archivée':value??'Non vérifiée';}
export const objectiveLabels:Record<string,string>={active:'Actif',paused:'En pause',done:'Atteint',archived:'Archivé'};
// Conserve les tâches orphelines et protège les dossiers anciens d'un cycle parent/enfant.
export function taskTree(tasks:MissionTask[]):{task:MissionTask;depth:number}[]{
  const ids=new Set(tasks.map(t=>t.id)), children=new Map<number,MissionTask[]>(),seen=new Set<number>(),out:{task:MissionTask;depth:number}[]=[];
  for(const t of tasks)if(t.parent_id!==null){const list=children.get(t.parent_id)??[];list.push(t);children.set(t.parent_id,list);}
  function visit(root:MissionTask){
    const stack=[{task:root,depth:0}];
    while(stack.length){const node=stack.pop()!;if(seen.has(node.task.id))continue;seen.add(node.task.id);out.push(node);
      for(const child of [...(children.get(node.task.id)??[])].reverse())stack.push({task:child,depth:node.depth+1});}
  }
  for(const t of tasks)if(t.parent_id===null||!ids.has(t.parent_id))visit(t);
  for(const t of tasks)if(!seen.has(t.id))visit(t);
  return out;
}
