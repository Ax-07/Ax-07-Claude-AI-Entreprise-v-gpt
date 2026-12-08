import {record} from '../missions/model.ts';
import {ident,parseDoc,equal,duration,TICKS,type Doc,type Project,type Asset} from './model.ts';
import {rights} from './templates.ts';
export const labels={pending:'En attente',approved:'Approuvée',rejected:'Rejetée',applied:'Appliquée'} as const;
export type Status=keyof typeof labels;
export type Summary={id:string;project_id:string;revision:number;digest:string;status:Status;created:string;applied_revision:number|null};
export type Proposal=Summary&{provider:string;brief:string;duration_ticks:number;before:Doc;after:Doc;analysis:{id:string;kind:string;technical:boolean}[]};
const int=(v:unknown,min:number,max:number):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max;
export function parseSummary(x:unknown):Summary|null{
 if(!record(x)||!ident(x.id)||!ident(x.project_id)||!int(x.revision,1,Number.MAX_SAFE_INTEGER-1)||typeof x.digest!=='string'||!/^[a-f0-9]{64}$/.test(x.digest)||typeof x.status!=='string'||!Object.hasOwn(labels,x.status)||typeof x.created!=='string'||(x.status==='applied'?x.applied_revision!==x.revision+1:x.applied_revision!==null))return null;
 return {id:x.id,project_id:x.project_id,revision:x.revision,digest:x.digest,status:x.status as Status,created:x.created,applied_revision:x.applied_revision as number|null};
}
export function parseList(x:unknown,pid:string){if(!Array.isArray(x)||x.length>500)return null;const a=x.map(parseSummary);return a.some(r=>!r||r.project_id!==pid)||new Set(a.map(r=>r?.id)).size!==a.length?null:a as Summary[];}
export function parseProposal(x:unknown):Proposal|null{
 const s=parseSummary(x);if(!s||!record(x)||x.proposal_id!==s.id||x.source_project!==s.project_id||x.source_revision!==s.revision||typeof x.provider!=='string'||typeof x.brief!=='string'||!int(x.duration_ticks,1,600*TICKS)||!Array.isArray(x.analysis)||x.analysis.length<1||x.analysis.length>12)return null;
 const before=parseDoc(x.before),after=parseDoc(x.after);if(!before||!after||before.archived||after.archived)return null;
 const analysis:Proposal['analysis']=[];
 for(const a of x.analysis){if(!record(a)||!ident(a.id)||typeof a.kind!=='string'||!['video','audio','image'].includes(a.kind))return null;analysis.push({id:a.id,kind:a.kind,technical:Object.hasOwn(a,'technical')});}
 if(new Set(analysis.map(a=>a.id)).size!==analysis.length)return null;
 return {...s,provider:x.provider,brief:x.brief,duration_ticks:x.duration_ticks,before,after,analysis};
}
export function proposeData(p:Project,brief:string,seconds:number,ids:string[],assets:Map<string,Asset>){
 if(!ident(p.id)||p.document.archived||!int(p.revision,1,Number.MAX_SAFE_INTEGER-1)||!brief.trim()||[...brief].length>1000||!int(seconds,1,600)||ids.length<1||ids.length>12||new Set(ids).size!==ids.length||ids.some(id=>!ident(id)||!assets.has(id)||!rights(assets.get(id)!))||ids.reduce((n,id)=>n+assets.get(id)!.size,0)>512*1024*1024)throw Error('Brief, durée, médias ou droits invalides.');
 return {expected_revision:p.revision,brief:brief.trim(),duration_ticks:seconds*TICKS,asset_ids:ids,mode:'append'};
}
export type Decision='approve'|'reject'|'apply';
export function canDecide(p:Project,a:Proposal,op:Decision){
 if(p.id!==a.project_id||p.document.archived)return false;
 if(op==='reject')return a.status==='pending'||a.status==='approved';
 return (op==='approve'?a.status==='pending':op==='apply'&&a.status==='approved')&&p.revision===a.revision&&equal(p.document,a.before)&&a.provider==='simulation_locale'&&!a.analysis.some(x=>x.technical);
}
export function validAppend(p:Project,a:Proposal){
 return a.project_id===p.id&&a.revision===p.revision&&a.status==='pending'&&a.provider==='simulation_locale'&&!a.analysis.some(x=>x.technical)&&equal(a.before,p.document)&&equal(a.after.tracks.slice(0,a.before.tracks.length),a.before.tracks)&&equal(a.before.settings,a.after.settings)&&a.before.name===a.after.name&&duration(a.after)<=duration(a.before)+a.duration_ticks;
}
