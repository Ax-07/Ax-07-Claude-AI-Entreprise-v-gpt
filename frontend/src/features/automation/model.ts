import {record} from '../missions/model.ts';
export const labels:Record<string,string>={'trigger.manual':'Déclencheur manuel','agent.task':'Agent fictif','logic.condition':'Condition','control.approval':'Validation fictive','control.budget':'Budget fictif','internal.deliverable':'Livrable','internal.notification':'Notification fictive','studio.render':'Rendu fictif','cloud.generate':'Génération fictive'};
export type Field={kind:'text'|'choice'|'integer'|'id';maximum:number;choices:string[]};
export type Block={type:string;type_version:1;inputs:Record<string,string>;outputs:Record<string,string>;fields:Record<string,Field>;permissions:string[]};
export type Node={id:string;type:string;type_version:1;config:Record<string,string|number>;position:{x:number;y:number}};
export type Edge={from:string;output:string;to:string;input:string};
export type Doc={schema_version:1;name:string;description:string;autonomy:number;enabled:false;nodes:Node[];edges:Edge[];budget:{currency:'USD';max_step_microusd:number;max_run_microusd:number;max_day_microusd:number;max_month_microusd:number};limits:{max_steps:number;max_iterations:0;max_parallel_steps:1;max_duration_seconds:number;max_retries:0}};
export type Revision={workflow_id:string;version:number;head:number;digest:string;document:Doc;created_at:string;required_permissions:string[]};
export type Item={id:string;version:number;name:string;created_at:string};
export type Version={version:number;digest:string;author:string;created_at:string};
export type RunItem={id:string;version:number;state:string;created_at:string};
export type Page<T>={items:T[];next_offset:number|null};
export type Meta={blocks:Block[];exchange_enabled:boolean;workflows:Page<Item>};
export type Run=RunItem&{workflow_id:string;version_digest:string;event_revision:string;steps:{node_id:string;ordinal:number;state:string;reason:string|null;output:unknown}[]};
export const id=(v:unknown):v is string=>typeof v==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(v);
const text=(v:unknown):v is string=>typeof v==='string';
const int=(v:unknown,min=0,max=Number.MAX_SAFE_INTEGER):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max;
const digest=(v:unknown):v is string=>text(v)&&/^[a-f0-9]{64}$/.test(v);
const strings=(v:unknown):v is string[]=>Array.isArray(v)&&v.every(text);
const exact=(v:Record<string,unknown>,keys:string)=>Object.keys(v).sort().join(' ')===keys.split(' ').sort().join(' ');
const own=(v:object,k:string)=>Object.hasOwn(v,k);
const spec=(blocks:Block[],kind:string)=>blocks.find(b=>b.type===kind);
export function canonical(v:unknown):string{if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(record(v))return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';return JSON.stringify(v)??'null';}
export const equal=(a:unknown,b:unknown)=>canonical(a)===canonical(b);
function ports(x:unknown):Record<string,string>|null{
  if(!record(x)||!Object.entries(x).every(([k,v])=>id(k)&&['event','document','media_ref'].includes(String(v))&&text(v)))return null;return Object.fromEntries(Object.entries(x)) as Record<string,string>;
}
export function parseBlocks(x:unknown):Block[]|null{
  if(!Array.isArray(x)||x.length!==9)return null;const rows:Block[]=[];
  for(const r of x){if(!record(r)||!text(r.type)||!own(labels,r.type)||r.type_version!==1||!strings(r.permissions)||!record(r.fields))return null;
    const inputs=ports(r.inputs),outputs=ports(r.outputs);if(!inputs||!outputs)return null;
    const fields:Record<string,Field>=Object.create(null);
    for(const [k,v] of Object.entries(r.fields)){if(!id(k)||!record(v)||!(v.kind==='text'||v.kind==='choice'||v.kind==='integer'||v.kind==='id')||!int(v.maximum,0,1000000000)||!strings(v.choices)||v.kind==='choice'&&!v.choices.length)return null;fields[k]={kind:v.kind,maximum:v.maximum,choices:v.choices};}
    rows.push({type:r.type,type_version:1,inputs,outputs,fields,permissions:r.permissions});
  }return new Set(rows.map(r=>r.type)).size===9?rows:null;
}
export function fresh():Doc{return {schema_version:1,name:'Nouveau workflow',description:'',autonomy:3,enabled:false,nodes:[{id:'start',type:'trigger.manual',type_version:1,config:{},position:{x:30,y:50}}],edges:[],budget:{currency:'USD',max_step_microusd:0,max_run_microusd:0,max_day_microusd:0,max_month_microusd:0},limits:{max_steps:50,max_iterations:0,max_parallel_steps:1,max_duration_seconds:300,max_retries:0}};}
const validText=(v:unknown,max:number,min=0):v is string=>text(v)&&[...v].length>=min&&[...v].length<=max&&!/[\x00-\x08\x0b-\x1f\uD800-\uDFFF]/u.test(v);
function accepts(f:Field,v:unknown){return f.kind==='choice'?text(v)&&f.choices.includes(v):f.kind==='id'?id(v):f.kind==='integer'?int(v,0,f.maximum):validText(v,f.maximum,1);}
export function canConnect(d:Pick<Doc,'nodes'|'edges'>,blocks:Block[],e:Edge):boolean{
  const a=d.nodes.find(n=>n.id===e.from),b=d.nodes.find(n=>n.id===e.to),s=a&&spec(blocks,a.type),t=b&&spec(blocks,b.type);
  if(!a||!b||a.id===b.id||!s||!t||!own(s.outputs,e.output)||!own(t.inputs,e.input)||s.outputs[e.output]!==t.inputs[e.input]||d.edges.length>=100||d.edges.some(l=>l.to===e.to&&l.input===e.input))return false;
  const seen=new Set<string>(),todo=[e.to];while(todo.length){const n=todo.pop()!;if(n===e.from)return false;if(seen.has(n))continue;seen.add(n);todo.push(...d.edges.filter(l=>l.from===n).map(l=>l.to));}return true;
}
export function validateDoc(x:unknown,blocks:Block[]):x is Doc{
  if(!record(x)||!exact(x,'schema_version name description autonomy enabled nodes edges budget limits')||x.schema_version!==1||x.enabled!==false||!validText(x.name,200,1)||!x.name.trim()||!validText(x.description,2000)||!int(x.autonomy,1,4)||!record(x.budget)||!record(x.limits)||!Array.isArray(x.nodes)||!Array.isArray(x.edges))return false;
  const b=x.budget,l=x.limits;
  if(!exact(b,'currency max_step_microusd max_run_microusd max_day_microusd max_month_microusd')||b.currency!=='USD'||!int(b.max_step_microusd,0,1e9)||!int(b.max_run_microusd,b.max_step_microusd,1e9)||!int(b.max_day_microusd,b.max_run_microusd,1e9)||!int(b.max_month_microusd,b.max_day_microusd,1e9)||!exact(l,'max_steps max_iterations max_parallel_steps max_duration_seconds max_retries')||!int(l.max_steps,1,100)||l.max_iterations!==0||l.max_parallel_steps!==1||l.max_retries!==0||!int(l.max_duration_seconds,1,900)||x.nodes.length<1||x.nodes.length>50||x.nodes.length>l.max_steps||x.edges.length>100)return false;
  const nodes:Node[]=[];
  for(const n of x.nodes){if(!record(n)||!exact(n,'id type type_version config position')||!id(n.id)||!text(n.type)||n.type_version!==1||!record(n.config)||!record(n.position)||!exact(n.position,'x y')||!int(n.position.x,-100000,100000)||!int(n.position.y,-100000,100000)||nodes.some(v=>v.id===n.id))return false;
    const s=spec(blocks,n.type);if(!s||Object.keys(n.config).length!==Object.keys(s.fields).length||!Object.entries(s.fields).every(([k,v])=>record(n.config)&&own(n.config,k)&&accepts(v,n.config[k])))return false;
    nodes.push(n as Node);
  }
  if(nodes.filter(n=>n.type==='trigger.manual').length!==1)return false;
  const d:{nodes:Node[];edges:Edge[]}={nodes,edges:[]};
  for(const e of x.edges){if(!record(e)||!exact(e,'from output to input')||!id(e.from)||!id(e.output)||!id(e.to)||!id(e.input)||!canConnect(d,blocks,e as Edge))return false;d.edges.push(e as Edge);}
  if(nodes.some(n=>Object.keys(spec(blocks,n.type)!.inputs).some(p=>!d.edges.some(e=>e.to===n.id&&e.input===p))))return false;
  return new TextEncoder().encode(canonical(x)).length<=100000;
}
export function addNode(d:Doc,b:Block,nid:string):Doc{
  if(!id(nid)||d.nodes.some(n=>n.id===nid)||d.nodes.length>=50||b.type==='trigger.manual')throw Error('Ajout indisponible.');
  const config=Object.fromEntries(Object.entries(b.fields).map(([k,f])=>[k,f.kind==='choice'?f.choices[0]:f.kind==='integer'?0:f.kind==='id'?'demo':'Texte fictif']));
  return {...d,nodes:[...d.nodes,{id:nid,type:b.type,type_version:1,config,position:{x:30+Math.floor(d.nodes.length/4)*240,y:50+(d.nodes.length%4)*120}}]};
}
export function removeNode(d:Doc,nid:string):Doc{if(d.nodes.find(n=>n.id===nid)?.type==='trigger.manual')throw Error('Déclencheur obligatoire.');return {...d,nodes:d.nodes.filter(n=>n.id!==nid),edges:d.edges.filter(e=>e.from!==nid&&e.to!==nid)};}
export function parsePage<T>(x:unknown,offset:number,parse:(r:unknown)=>T|null):Page<T>|null{
  if(!record(x)||!Array.isArray(x.items)||x.items.length>50||!(x.next_offset===null||x.next_offset===offset+50&&x.items.length===50))return null;
  const rows=x.items.map(parse);return rows.some(r=>r===null)?null:{items:rows as T[],next_offset:x.next_offset};
}
export function parseMeta(x:unknown,offset:number):Meta|null{
  if(!record(x)||x.mode!=='simulation'||typeof x.exchange_enabled!=='boolean')return null;const blocks=parseBlocks(x.blocks),workflows=parsePage(x.workflows,offset,r=>record(r)&&id(r.id)&&int(r.version,1)&&text(r.name)&&text(r.created_at)?{id:r.id,version:r.version,name:r.name,created_at:r.created_at}:null);
  return blocks&&workflows?{blocks,exchange_enabled:x.exchange_enabled,workflows}:null;
}
export function parseRevision(x:unknown,blocks:Block[]):Revision|null{
  if(!record(x)||x.status!=='draft'||!id(x.workflow_id)||!int(x.version,1)||!int(x.head,x.version)||!digest(x.digest)||!text(x.created_at)||!strings(x.required_permissions)||!validateDoc(x.document,blocks))return null;
  return {workflow_id:x.workflow_id,version:x.version,head:x.head,digest:x.digest,document:x.document,created_at:x.created_at,required_permissions:x.required_permissions};
}
export const states=['queued','running','paused','succeeded','failed','cancelled'];
export const terminal=(state:string)=>['succeeded','failed','cancelled'].includes(state);
export const parseVersion=(r:unknown):Version|null=>record(r)&&int(r.version,1)&&digest(r.digest)&&text(r.author)&&text(r.created_at)?{version:r.version,digest:r.digest,author:r.author,created_at:r.created_at}:null;
export const parseRunItem=(r:unknown):RunItem|null=>record(r)&&id(r.id)&&int(r.version,1)&&text(r.state)&&states.includes(r.state)&&text(r.created_at)?{id:r.id,version:r.version,state:r.state,created_at:r.created_at}:null;
export function parseRun(x:unknown):Run|null{
  const r=parseRunItem(x);if(!r||!record(x)||x.mode!=='simulation'||x.mock_guarded!==false||x.fixture_approval!==0||x.simulated_cost_microusd!==0||!id(x.workflow_id)||!digest(x.version_digest)||!text(x.event_revision)||!/^\d{1,19}$/.test(x.event_revision)||!Array.isArray(x.steps)||x.steps.length<1||x.steps.length>50)return null;
  const steps:Run['steps']=[];
  for(const s of x.steps){if(!record(s)||!id(s.node_id)||s.ordinal!==steps.length||!text(s.state)||!(s.reason===null||text(s.reason))||!own(s,'output')||steps.some(t=>t.node_id===s.node_id))return null;steps.push({node_id:s.node_id,ordinal:steps.length,state:s.state,reason:s.reason,output:s.output});}
  return {...r,workflow_id:x.workflow_id,version_digest:x.version_digest,event_revision:x.event_revision,steps};
}
export type Control='advance'|'pause'|'resume'|'cancel';
export function canControl(r:Run,a:Control){return a==='advance'||a==='pause'?['queued','running'].includes(r.state):a==='resume'?r.state==='paused':a==='cancel'&&!terminal(r.state);}
