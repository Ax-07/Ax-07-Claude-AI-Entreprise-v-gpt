import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
import {ident,parseDoc,parseProject,parseProjects,parseHistory,parseAsset,parseAssets,projectName,presets,changedDoc,equal,uploadValid,type Command,type Project,type Doc} from '../features/studio/model.ts';
import {parseJob,parseJobs,validProfile,cancellable,preflight,type Profile,type Job} from '../features/studio/exports.ts';
import type {Asset} from '../features/studio/model.ts';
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
