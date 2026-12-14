import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
import {ident,parseDoc,parseProject,parseProjects,parseHistory,parseAsset,parseAssets,projectName,presets,changedDoc,equal,uploadValid,type Command,type Project,type Doc} from '../features/studio/model.ts';
import {parseJob,parseJobs,validProfile,cancellable,preflight,type Profile,type Job} from '../features/studio/exports.ts';
import type {Asset} from '../features/studio/model.ts';
import {parseAnimatedDoc,type AnimatedDoc} from '../features/studio/automation-document.ts';
import * as Templates from '../features/studio/templates.ts';
import * as Arrangements from '../features/studio/arrangements.ts';
import {parseWaveform,parseAudioEnvelopes} from '../features/studio/waveform.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
const root='/api/studio-edit';
function projectPath(id:string){if(!ident(id))throw new ApiError(400,'Projet invalide.');return '/projects/'+id;}
async function request<T>(path:string,parse:(x:unknown)=>T|null,io:IO={},body?:object|Blob,raw=false):Promise<T>{
 const write=body!==undefined;let r:Response;
 try{r=await (io.fetcher??globalThis.fetch)(root+path,{method:write?'POST':'GET',credentials:'same-origin',cache:'no-store',redirect:'error',signal:write?undefined:io.signal,headers:write?{Accept:'application/json','Content-Type':raw?'application/octet-stream':'application/json','X-AI-Studio':'1'}:{Accept:'application/json'},...(write?{body:raw?body as Blob:JSON.stringify(body)}:{})});}catch(e){if(write)throw new UncertainWriteError();throw e;}
 if(write&&(r.status>=500||r.status===408))throw new UncertainWriteError();
 if(!r.ok){const e:unknown=await r.json().catch(()=>null);throw new ApiError(r.status,record(e)&&typeof e.error==='string'?e.error:'Studio : requête refusée ('+r.status+').');}
 const x=parse(await r.json().catch(()=>null));if(x===null){if(write)throw new UncertainWriteError();throw new ApiError(502,'Contrat Studio inattendu.');}return x;
}
export const getProjects=(io?:IO)=>request('/projects',parseProjects,io);
export const getAssets=(io?:IO)=>request('/assets',parseAssets,io);
export const getProject=(id:string,io?:IO)=>request(projectPath(id),x=>{const p=parseProject(x);return p?.id===id?p:null;},io);
export const getHistory=(id:string,io?:IO)=>request(projectPath(id)+'/history',parseHistory,io);
export async function execute(c:Command,io:IO={}):Promise<Project>{
 if(c.kind==='create'){
  const name=projectName(c.name);if(!presets.includes(c.preset))throw new ApiError(400,'Format invalide.');
  const [width,height]=c.preset==='16:9'?[1920,1080]:c.preset==='9:16'?[1080,1920]:[1080,1080];
  return request('/projects',x=>{const p=parseProject(x);return p&&p.revision===1&&equal(p.document,{schema_version:1,name,archived:false,settings:{width,height,fps_num:30,fps_den:1},asset_ids:[],tracks:[]})?p:null;},io,{name,preset:c.preset});
 }
 const b=c.base,path=projectPath(b.id);if(!parseProject(b))throw new ApiError(400,'Révision invalide.');
 const expected_revision=b.revision;
 if(c.kind==='duplicate'){
  const name=projectName(c.name);
  return request(path+'/duplicate',x=>{const p=parseProject(x);return p&&p.id!==b.id&&p.revision===1&&equal(p.document,{...b.document,name,archived:false})?p:null;},io,{expected_revision,name});
 }
 let op:string=c.kind,payload:Record<string,unknown>={expected_revision},expected:unknown;
 if(c.kind==='rename'||c.kind==='archive'||c.kind==='attach'){op='save';expected=changedDoc(c);payload.document=expected;}
 else if(c.kind==='restore'){if(!Number.isSafeInteger(c.revision)||c.revision<1||c.revision>b.revision)throw new ApiError(400,'Révision historique invalide.');payload.revision=c.revision;}
 else if(c.kind==='undo'&&!b.can_undo||c.kind==='redo'&&!b.can_redo)throw new ApiError(409,'Opération indisponible.');
 else if(c.kind!=='undo'&&c.kind!=='redo')throw new ApiError(400,'Opération inconnue.');
 return request(path+'/'+op,x=>{const p=parseProject(x);return p&&p.id===b.id&&p.revision===b.revision+1&&(expected===undefined||equal(p.document,expected))?p:null;},io,payload);
}
export async function upload(f:File,io:IO={}){
 if(!uploadValid(f))throw new ApiError(400,'Format ou taille du fichier non autorisé (256 Mio maximum).');
 return request('/assets/upload?'+new URLSearchParams({name:f.name}),x=>{const a=parseAsset(x);return a&&a.size===f.size?a:null;},io,f,true);
}

export async function saveMontage(base:Project,document:Doc,io:IO={}){
 if(!parseProject(base)||base.document.archived||!parseDoc(document)||document.archived||document.name!==base.document.name||!equal(document.settings,base.document.settings)||equal(document,base.document))throw new ApiError(400,'Modification du montage invalide.');
 return request(projectPath(base.id)+'/save',x=>{const p=parseProject(x);return p&&p.id===base.id&&p.revision===base.revision+1&&equal(p.document,document)?p:null;},io,{expected_revision:base.revision,document});
}

export async function getExports(pid:string,io?:IO){if(!ident(pid))throw new ApiError(400,'Projet invalide.');return request('/exports?'+new URLSearchParams({project:pid}),x=>parseJobs(x,pid),io);}
export async function enqueueExport(p:Project,profile:Profile,assets:Map<string,Asset>,io:IO={}){
 if(!parseProject(p)||!validProfile(profile)||preflight(p.document,assets).errors.length)throw new ApiError(400,'Montage ou profil incompatible avec le rendu E1.');
 return request('/exports',x=>{const j=parseJob(x);return j&&j.project_id===p.id&&j.revision===p.revision&&j.profile===profile&&j.status==='queued'?j:null;},io,{project_id:p.id,expected_revision:p.revision,profile});
}
export async function cancelExport(j:Job,io:IO={}){
 if(!parseJob(j)||!cancellable(j))throw new ApiError(400,'Export non annulable.');
 return request('/exports/'+j.id+'/cancel',x=>{const r=parseJob(x);return r&&r.id===j.id&&r.project_id===j.project_id&&r.revision===j.revision&&r.profile===j.profile&&!cancellable(r)?r:null;},io,{});
}

function templatePath(id:string,v?:number){if(!ident(id)||v!==undefined&&!Templates.version(v))throw new ApiError(400,'Modèle invalide.');return '/templates/'+id+(v===undefined?'':'/'+v);}
export const getTemplates=(io?:IO)=>request('/templates',x=>Templates.parseList(x),io);
export const getTemplateVersions=(id:string,io?:IO)=>request(templatePath(id),x=>Templates.parseList(x,id),io);
export const getTemplate=(id:string,v:number,io?:IO)=>request(templatePath(id,v),x=>{const t=Templates.parseTemplate(x);return t?.template_id===id&&t.version===v?t:null;},io);
export async function executeTemplate(c:Templates.TemplateCommand,assets:Map<string,Asset>,io:IO={}){
 if(c.kind==='capture'){
  const body=Templates.captureData(c.project,c.name,c.category),head=c.head;
  if(head&&(!Templates.parseSummary(head)||head.version>=50))throw new ApiError(400,'Version invalide.');
  const t=await request(head?templatePath(head.template_id)+'/versions':'/templates',x=>{const t=Templates.parseTemplate(x);return t&&t.version===(head?head.version+1:1)&&(!head||t.template_id===head.template_id)&&t.source_project===c.project.id&&t.source_revision===c.project.revision&&t.name===body.name&&t.category===body.category?t:null;},io,head?{...body,expected_version:head.version}:body);
  return {kind:'template' as const,value:t};
 }
 if(!Templates.parseTemplate(c.template))throw new ApiError(400,'Modèle invalide.');
 const t=c.template,path=templatePath(t.template_id,t.version),name=projectName(c.name);
 if(c.kind==='duplicate'){
  const value=await request(path+'/duplicate',x=>{const r=Templates.parseTemplate(x);return r&&r.template_id!==t.template_id&&r.version===1&&r.name===name&&r.category===t.category&&equal(r.document,t.document)&&equal(r.parameters,t.parameters)?r:null;},io,{name});
  return {kind:'template' as const,value};
 }
 const parameters=Templates.templateValues(t,c.draft,assets);
 const value=await request(path+'/instantiate',x=>{const p=parseProject(x);return p&&p.revision===1&&p.id!==t.source_project&&p.document.name===name&&!p.document.archived?p:null;},io,{name,parameters});
 return {kind:'project' as const,value};
}
function arrangementPath(pid:string,aid?:string){if(!ident(pid)||aid!==undefined&&!ident(aid))throw new ApiError(400,'Proposition invalide.');return '/arrangements/'+pid+(aid?'/'+aid:'');}
export const getArrangements=(pid:string,io?:IO)=>request(arrangementPath(pid),x=>Arrangements.parseList(x,pid),io);
export const getArrangement=(pid:string,aid:string,io?:IO)=>request(arrangementPath(pid,aid),x=>{const a=Arrangements.parseProposal(x);return a?.id===aid&&a.project_id===pid?a:null;},io);
export async function proposeArrangement(p:Project,brief:string,seconds:number,ids:string[],assets:Map<string,Asset>,io:IO={}){
 const body=Arrangements.proposeData(p,brief,seconds,ids,assets);
 return request(arrangementPath(p.id),x=>{const a=Arrangements.parseProposal(x);return a&&Arrangements.validAppend(p,a)&&a.brief===body.brief&&a.duration_ticks===body.duration_ticks&&equal(a.analysis.map(v=>v.id),ids)?a:null;},io,body);
}
export async function decideArrangement(p:Project,a:Arrangements.Proposal,op:Arrangements.Decision,io:IO={}){
 if(!Arrangements.parseProposal({...a,proposal_id:a.id,source_project:a.project_id,source_revision:a.revision,analysis:a.analysis.map(x=>({id:x.id,kind:x.kind,...(x.technical?{technical:{}}:{})}))})||!Arrangements.canDecide(p,a,op))throw new ApiError(400,'Décision indisponible.');
 return request(arrangementPath(p.id,a.id)+'/'+op,x=>{
  const raw=op==='apply'&&record(x)?x.proposal:x,r=Arrangements.parseProposal(raw);
  if(!r||r.id!==a.id||r.project_id!==p.id||r.revision!==a.revision||r.digest!==a.digest||r.status!==({approve:'approved',reject:'rejected',apply:'applied'} as const)[op])return null;
  if(op==='apply'){const project=record(x)?parseProject(x.project):null;if(!project||project.id!==p.id||project.revision!==p.revision+1||!equal(project.document,a.after))return null;}
  return r;
 },io,{expected_revision:a.revision,digest:a.digest});
}

export type NativeLaunchCapability={schema:1;enabled:boolean;busy:boolean};
export function getNativeLaunch(io?:IO){
 return request<NativeLaunchCapability>('/native-launch',x=>record(x)&&Object.keys(x).length===3&&x.schema===1&&typeof x.enabled==='boolean'&&typeof x.busy==='boolean'?{schema:1,enabled:x.enabled,busy:x.busy}:null,io);
}
export async function launchNative(p:Project,confirmed:boolean,io:IO={}){
 if(!parseProject(p)||p.document.archived||confirmed!==true)throw new ApiError(400,'Confirmation du lancement natif requise.');
 return request('/native-launch',x=>record(x)&&Object.keys(x).length===4&&x.schema===1&&x.id===p.id&&x.revision===p.revision&&x.status==='started'?{id:p.id,revision:p.revision,status:'started' as const}:null,io,{id:p.id,expected_revision:p.revision,confirm:true});
}

export type MonitorLayout={width:number;height:number;fps_num:number;fps_den:number;total:number;preview?:boolean};
export type MonitorState='preparing'|'ready'|'stopping'|'closed'|'error'|'stale';
export type MonitorSession={id:string;project_id:string;revision:number;state:MonitorState;message:string;layout:MonitorLayout|null;target:number|null;delivered:number|null;frame_serial:number|null;active:boolean;blocked:boolean};
export type MonitorStatus={schema:1;enabled:boolean;busy:boolean;session:MonitorSession|null};
function monitorInt(x:unknown,min:number,max:number):x is number{return typeof x==='number'&&Number.isSafeInteger(x)&&x>=min&&x<=max;}
function parseMonitor(x:unknown):MonitorStatus|null{
 if(!record(x)||Object.keys(x).length!==4||x.schema!==1||typeof x.enabled!=='boolean'||typeof x.busy!=='boolean')return null;
 if(x.session===null)return {schema:1,enabled:x.enabled,busy:x.busy,session:null};
 const s=x.session;
 if(!record(s)||Object.keys(s).length!==11||!ident(s.id)||!ident(s.project_id)||!monitorInt(s.revision,1,Number.MAX_SAFE_INTEGER)||typeof s.message!=='string'||s.message.length>1000||typeof s.active!=='boolean'||typeof s.blocked!=='boolean'||x.busy!==(s.active||s.blocked))return null;
 const states:MonitorState[]=['preparing','ready','stopping','closed','error','stale'];
 if(typeof s.state!=='string'||!states.includes(s.state as MonitorState))return null;
 let layout:MonitorLayout|null=null;
 if(s.layout!==null){
  const l=s.layout;if(!record(l)||(Object.keys(l).length!==5&&!(Object.keys(l).length===6&&l.preview===true))||!monitorInt(l.width,1,960)||!monitorInt(l.height,1,540)||!monitorInt(l.fps_num,1,240000)||!monitorInt(l.fps_den,1,100000)||!monitorInt(l.total,1,72000000))return null;
  layout={width:l.width,height:l.height,fps_num:l.fps_num,fps_den:l.fps_den,total:l.total,...(l.preview===true?{preview:true}:{})};
 }
 if(s.state==='ready'&&(!layout||!s.active)||s.target!==null&&(!layout||!monitorInt(s.target,0,layout.total-1))||s.delivered!==null&&(!layout||!monitorInt(s.delivered,0,layout.total-1)||s.state!=='ready'||s.target!==s.delivered))return null;
 if(s.delivered===null?s.frame_serial!==null:!monitorInt(s.frame_serial,1,Number.MAX_SAFE_INTEGER))return null;
 return {schema:1,enabled:x.enabled,busy:x.busy,session:{id:s.id,project_id:s.project_id,revision:s.revision,state:s.state as MonitorState,message:s.message,layout,target:s.target as number|null,delivered:s.delivered as number|null,frame_serial:s.frame_serial as number|null,active:s.active,blocked:s.blocked}};
}
export const getNativeMonitor=(io?:IO)=>request('/native-monitor',parseMonitor,io);
export function openNativeMonitor(p:Project,confirmed:boolean,io:IO={}){
 if(!parseProject(p)||p.document.archived||confirmed!==true)throw new ApiError(400,'Confirmation de préparation requise.');
 return request('/native-monitor/open',x=>{const r=parseMonitor(x);return r?.session?.project_id===p.id&&r.session.revision===p.revision?r:null;},io,{project_id:p.id,expected_revision:p.revision,confirm:true});
}
export function seekNativeMonitor(s:MonitorSession,position:number,io:IO={}){
 if(!ident(s.id)||s.state!=='ready'||!s.layout||!monitorInt(position,0,s.layout.total-1))throw new ApiError(400,'Image hors timeline.');
 return request('/native-monitor/'+s.id+'/seek',x=>{const r=parseMonitor(x);return r?.session?.id===s.id&&r.session.project_id===s.project_id&&r.session.revision===s.revision&&r.session.target===position?r:null;},io,{position});
}
export function closeNativeMonitor(s:MonitorSession,io:IO={}){
 if(!ident(s.id))throw new ApiError(400,'Session de lecture invalide.');
 return request('/native-monitor/'+s.id+'/close',x=>{const r=parseMonitor(x);return r?.session?.id===s.id&&r.session.project_id===s.project_id&&r.session.revision===s.revision?r:null;},io,{});
}

export type NativeTiming={decodeUs:number;ipcUs:number;serverUs:number};
export type NativeFrame={width:number;height:number;rgb:Uint8Array;timing?:NativeTiming};
export async function getNativeFrame(s:MonitorSession,io:IO={}):Promise<NativeFrame>{
 if(!ident(s.id)||!ident(s.project_id)||!monitorInt(s.revision,1,Number.MAX_SAFE_INTEGER)||s.state!=='ready'||!s.active||!s.layout||!monitorInt(s.layout.width,1,960)||!monitorInt(s.layout.height,1,540)||!monitorInt(s.frame_serial,1,Number.MAX_SAFE_INTEGER)||!monitorInt(s.delivered,0,s.layout.total-1)||s.delivered!==s.target)throw new ApiError(400,'Image native indisponible.');
 const r=await (io.fetcher??globalThis.fetch)(root+'/native-monitor/'+s.id+'/frame/'+s.frame_serial,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',signal:io.signal,headers:{Accept:'application/octet-stream'}});
 return readNativeRGB(r,s,s.delivered!,s.frame_serial!);
}
export async function sampleNativeFrame(s:MonitorSession,position:number,io:IO={}):Promise<NativeFrame>{
 if(!ident(s.id)||!ident(s.project_id)||!monitorInt(s.revision,1,Number.MAX_SAFE_INTEGER)||s.state!=='ready'||!s.active||!s.layout||!monitorInt(s.layout.width,1,960)||!monitorInt(s.layout.height,1,540)||!monitorInt(position,0,s.layout.total-1))throw new ApiError(400,'Image native indisponible.');
 const r=await (io.fetcher??globalThis.fetch)(root+'/native-monitor/'+s.id+'/sample',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal:io.signal,headers:{Accept:'application/octet-stream','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify({position,expected_revision:s.revision})});
 return readNativeRGB(r,s,position,null);
}
export async function previewNativeFrame(s:MonitorSession,position:number,clip:string,values:{x:number;y:number;scale:number;rotation?:number},io:IO={}):Promise<NativeFrame>{
 if(!ident(s.id)||!ident(s.project_id)||!ident(clip)||!monitorInt(s.revision,1,Number.MAX_SAFE_INTEGER)||s.state!=='ready'||!s.active||!s.layout?.preview||!monitorInt(position,0,s.layout.total-1)||!monitorInt(values.x,-100,100)||!monitorInt(values.y,-100,100)||!monitorInt(values.scale,25,200)||values.rotation!==undefined&&!monitorInt(values.rotation,0,359))throw new ApiError(400,'Aperçu de geste indisponible.');
 const r=await (io.fetcher??globalThis.fetch)(root+'/native-monitor/'+s.id+'/preview',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal:io.signal,headers:{Accept:'application/octet-stream','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify({position,expected_revision:s.revision,clip,values:{x:values.x,y:values.y,scale:values.scale,...(values.rotation!==undefined?{rotation:values.rotation}:{})}})});
 return readNativeRGB(r,s,position,null,true);
}
async function readNativeRGB(r:Response,s:MonitorSession,position:number,serial:number|null,preview=false):Promise<NativeFrame>{
 const {width,height}=s.layout!,size=width*height*3;
 const invalid=()=>new ApiError(502,'Contrat RGB inattendu.');
 try{
  if(r.status!==200)throw new ApiError(r.status,'Image native non disponible ('+r.status+'). Relis l’état.');
  const expected={'Content-Type':'application/octet-stream','Content-Length':String(size),'X-Studio-Session':s.id,'X-Studio-Project':s.project_id,'X-Studio-Revision':String(s.revision),'X-Studio-Position':String(position),'X-Studio-Width':String(width),'X-Studio-Height':String(height)};
  if(r.headers.get('X-Studio-Preview')!==(preview?'1':null))throw invalid();
  const decoded=r.headers.get('X-Studio-Serial');
  if(!decoded||!/^[1-9][0-9]{0,15}$/.test(decoded)||!monitorInt(Number(decoded),1,Number.MAX_SAFE_INTEGER)||serial!==null&&decoded!==String(serial))throw invalid();
  if(Object.entries(expected).some(([k,v])=>r.headers.get(k)!==v)||r.headers.has('Content-Encoding')||!r.body)throw invalid();
  const rgb=new Uint8Array(size),reader=r.body.getReader();
  let offset=0;
  try{
   for(;;){
    const {done,value}=await reader.read();
    if(done)break;
    if(offset+value.length>size)throw invalid();
    rgb.set(value,offset);offset+=value.length;
   }
   if(offset!==size)throw invalid();
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
  const timingKeys=['X-Studio-Decode-Us','X-Studio-IPC-Us','X-Studio-Server-Us'] as const;
  const times=timingKeys.map(k=>r.headers.get(k));
  if(times.every(x=>x===null))return {width,height,rgb};
  if(times.some(x=>x===null||!/^[0-9]{1,9}$/.test(x)||!monitorInt(Number(x),0,30000000)))throw invalid();
  const [decodeUs,ipcUs,serverUs]=times.map(Number);
  if(decodeUs+ipcUs>serverUs)throw invalid();
  return {width,height,rgb,timing:{decodeUs,ipcUs,serverUs}};
 }catch(e){if(!r.bodyUsed)await r.body?.cancel().catch(()=>{});throw e;}
}
export function nativeFrameRGBA(frame:NativeFrame,target?:Uint8ClampedArray<ArrayBuffer>):Uint8ClampedArray<ArrayBuffer>{
 const {width,height,rgb}=frame;
 if(!monitorInt(width,1,960)||!monitorInt(height,1,540)||rgb.length!==width*height*3)throw new ApiError(502,'Image RGB tronquée.');
 const rgba=target??new Uint8ClampedArray(width*height*4);
 if(rgba.length!==width*height*4)throw new ApiError(502,'Tampon RGBA invalide.');
 for(let i=0,j=0;i<rgb.length;i+=3,j+=4){rgba[j]=rgb[i];rgba[j+1]=rgb[i+1];rgba[j+2]=rgb[i+2];rgba[j+3]=255;}
 return rgba;
}

export type NativePCM={samples:number;pcm:Uint8Array};
export async function getNativePCM(s:MonitorSession,io:IO={}):Promise<NativePCM>{
 if(!ident(s.id)||!ident(s.project_id)||!monitorInt(s.revision,1,Number.MAX_SAFE_INTEGER)||s.state!=='ready'||!s.active||!s.layout)throw new ApiError(400,'Mixage natif indisponible.');
 const l=s.layout,total=Math.ceil(l.total*48000*l.fps_den/l.fps_num);
 if(!monitorInt(total,1,14400000))throw new ApiError(400,'Durée PCM hors limites.');
 const r=await (io.fetcher??globalThis.fetch)(root+'/native-monitor/'+s.id+'/audio/'+s.revision,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',signal:io.signal,headers:{Accept:'application/octet-stream'}});
 const invalid=()=>new ApiError(502,'Contrat PCM inattendu.');
 try{
  if(r.status!==200)throw new ApiError(r.status,'Mixage audio non disponible ('+r.status+').');
  const count=r.headers.get('X-Studio-Samples'),samples=Number(count),size=samples*4;
  if(count===null||!/^(0|[1-9][0-9]{0,7})$/.test(count)||(samples!==0&&samples!==total))throw invalid();
  const expected={'Content-Type':'application/octet-stream','Content-Length':String(size),'X-Studio-Session':s.id,'X-Studio-Project':s.project_id,'X-Studio-Revision':String(s.revision),'X-Studio-Rate':'48000','X-Studio-Channels':'2','X-Studio-PCM':'s16le'};
  if(Object.entries(expected).some(([k,v])=>r.headers.get(k)!==v)||r.headers.has('Content-Encoding')||!r.body)throw invalid();
  const pcm=new Uint8Array(size),reader=r.body.getReader();
  let offset=0;
  try{
   for(;;){
    const {done,value}=await reader.read();
    if(done)break;
    if(offset+value.length>size)throw invalid();
    pcm.set(value,offset);offset+=value.length;
   }
   if(offset!==size)throw invalid();
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
  return {samples,pcm};
 }catch(e){if(!r.bodyUsed)await r.body?.cancel().catch(()=>{});throw e;}
}

export type SavedAutomation={version:number;document:AnimatedDoc|null};
function automationPath(base:Project,clip:string){
 if(!parseProject(base)||!ident(clip))throw new ApiError(400,'Brouillon invalide.');
 return projectPath(base.id)+'/automation/'+clip;
}
function parseSavedAutomation(x:unknown,base:Project,clip:string,assets:Map<string,Asset>):SavedAutomation|null{
 if(!record(x)||x.project_id!==base.id||x.revision!==base.revision||x.clip_id!==clip||typeof x.version!=='number'||!Number.isSafeInteger(x.version)||x.version<0)return null;
 if(x.document===null)return x.version===0?{version:0,document:null}:null;
 const d=parseAnimatedDoc(x.document,assets);
 if(!d||x.version===0)return null;
 const stripped=structuredClone(d);
 for(const t of stripped.tracks)for(const c of t.clips){if(c.id!==clip&&c.automation)return null;delete c.automation;}
 if(!equal({...stripped,schema_version:base.document.schema_version},base.document))return null;
 return {version:x.version,document:d};
}
export function loadAutomation(base:Project,clip:string,assets:Map<string,Asset>,io:IO={}){
 return request(automationPath(base,clip)+'?revision='+base.revision,x=>parseSavedAutomation(x,base,clip,assets),io);
}
export function saveAutomation(base:Project,clip:string,version:number,document:AnimatedDoc,assets:Map<string,Asset>,io:IO={}){
 if(!parseAnimatedDoc(document,assets)||!Number.isSafeInteger(version)||version<0)throw new ApiError(400,'Brouillon invalide.');
 return request(automationPath(base,clip),x=>{
  if(!record(x))return null;
  const project=parseProject(x.project);
  if(!project||project.id!==base.id||!equal(project.document,base.document)||![base.revision,base.revision+1].includes(project.revision))return null;
  const r=parseSavedAutomation(x,project,clip,assets);
  if(!r||!equal(r.document,document))return null;
  if(project.revision===base.revision?r.version!==version:r.version!==1||!project.can_undo||project.can_redo)return null;
  return {...r,project};
 },io,{expected_revision:base.revision,expected_version:version,document});
}

export function getWaveform(asset:Asset,io:IO={}){
 if(!ident(asset.id)||asset.kind!=='audio')throw new ApiError(400,'Source audio invalide.');
 return request('/assets/'+asset.id+'/waveform',x=>parseWaveform(x,asset),io);
}

export function loadAudioEnvelopes(base:Project,assets:Map<string,Asset>,io:IO={}){
 return request(projectPath(base.id)+'/audio-envelopes?revision='+base.revision,x=>parseAudioEnvelopes(x,base,assets),io);
}
