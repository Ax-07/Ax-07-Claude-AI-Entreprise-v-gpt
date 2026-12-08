import {record} from '../missions/model.ts';
export const TICKS=240000,MAX_TIME=6*3600*TICKS,MAX_UPLOAD=256*1024*1024;
export const presets=['16:9','9:16','1:1'] as const;
export type Preset=typeof presets[number];
export const ident=(v:unknown):v is string=>typeof v==='string'&&/^[a-f0-9]{32}$/.test(v);
const text=(v:unknown):v is string=>typeof v==='string';
const integer=(v:unknown,min=0,max=Number.MAX_SAFE_INTEGER):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max;
const label=(v:unknown,n=120):v is string=>text(v)&&v.trim().length>0&&[...v].length<=n&&!/[\x00-\x1f\x7f]/.test(v);
const exact=(v:Record<string,unknown>,keys:string)=>Object.keys(v).sort().join(' ')===keys.split(' ').sort().join(' ');
export const trackTypes=['video','image','overlay','text','subtitle','narration','music','audio'] as const;
export type Clip={id:string;asset_id:string|null;start:number;source_in:number;duration:number;text?:string;effects?:Record<string,number>};
export type Track={id:string;type:typeof trackTypes[number];name:string;locked:boolean;muted:boolean;hidden:boolean;clips:Clip[]};
export type Doc={schema_version:1|2;name:string;archived:boolean;settings:{width:number;height:number;fps_num:number;fps_den:number};asset_ids:string[];tracks:Track[]};
export type Project={id:string;revision:number;document:Doc;can_undo:boolean;can_redo:boolean;updated:string};
export type History={revision:number;kind:string;target:number;created:string};
export type License={status:'unknown'|'owned'|'licensed'|'public_domain'|'restricted';holder:string;reference:string;notes:string};
export type Asset={id:string;sha256:string;filename:string;size:number;kind:'video'|'image'|'audio';duration_ticks:number;width:number|null;height:number|null;codec:string;created:string;license:License};
export function canonical(v:unknown):string{if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(record(v))return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';return JSON.stringify(v)??'null';}
export const equal=(a:unknown,b:unknown)=>canonical(a)===canonical(b);
export function parseDoc(x:unknown):Doc|null{
 if(!record(x)||!exact(x,'schema_version name archived settings asset_ids tracks')||(x.schema_version!==1&&x.schema_version!==2)||!label(x.name)||typeof x.archived!=='boolean'||!record(x.settings)||!exact(x.settings,'width height fps_num fps_den')||!integer(x.settings.width,16,4096)||x.settings.width%2||!integer(x.settings.height,16,4096)||x.settings.height%2||!integer(x.settings.fps_num,1,60000)||!integer(x.settings.fps_den,1,1001)||!['24/1','25/1','30/1','50/1','60/1','24000/1001','30000/1001','60000/1001'].includes(x.settings.fps_num+'/'+x.settings.fps_den)||!Array.isArray(x.asset_ids)||x.asset_ids.length>500||!x.asset_ids.every(ident)||new Set(x.asset_ids).size!==x.asset_ids.length||!Array.isArray(x.tracks)||x.tracks.length>32)return null;
 const seen=new Set<string>(),ids=new Set(x.asset_ids);
 for(const t of x.tracks){
  if(!record(t)||!exact(t,'id type name locked muted hidden clips')||!ident(t.id)||seen.has(t.id)||!trackTypes.some(k=>k===t.type)||!label(t.name)||typeof t.locked!=='boolean'||typeof t.muted!=='boolean'||typeof t.hidden!=='boolean'||!Array.isArray(t.clips)||t.clips.length>500)return null;
  seen.add(t.id);const caption=t.type==='text'||t.type==='subtitle';
  for(const c of t.clips){
   if(!record(c)||!ident(c.id)||seen.has(c.id)||!integer(c.start,0,MAX_TIME)||!integer(c.source_in,0,MAX_TIME)||!integer(c.duration,1,MAX_TIME)||c.start+c.duration>MAX_TIME)return null;
   const base='id asset_id start source_in duration';
   if(caption){if(x.schema_version!==2||!exact(c,base+' text')||c.asset_id!==null||c.source_in!==0||!label(c.text,160))return null;}
   else {if(!ident(c.asset_id)||!ids.has(c.asset_id)||(!exact(c,base)&&!(x.schema_version===2&&exact(c,base+' effects')&&record(c.effects)&&Object.entries(c.effects).every(([k,v])=>['volume','gain_db','audio_in','audio_out','scale','x','y','rotation','opacity','video_in','video_out'].includes(k)&&integer(v,-100,MAX_TIME)))))return null;}
   seen.add(c.id);
  }
 }
 // Préserver le document intégral v1/v2 : aucun champ de montage n'est reconstruit lors d'un renommage.
 return structuredClone(x) as unknown as Doc;
}
export function parseProject(x:unknown):Project|null{
 if(!record(x)||!ident(x.id)||!integer(x.revision,1)||typeof x.can_undo!=='boolean'||typeof x.can_redo!=='boolean'||!text(x.updated))return null;
 const document=parseDoc(x.document);return document?{id:x.id,revision:x.revision,document,can_undo:x.can_undo,can_redo:x.can_redo,updated:x.updated}:null;
}
function list<T extends {id:string}>(x:unknown,parse:(r:unknown)=>T|null):T[]|null{if(!Array.isArray(x))return null;const rows=x.map(parse);return rows.some(r=>r===null)||new Set(rows.map(r=>r?.id)).size!==rows.length?null:rows as T[];}
export const parseProjects=(x:unknown)=>list(x,parseProject);
export function parseHistory(x:unknown):History[]|null{
 if(!Array.isArray(x))return null;const rows:History[]=[];
 for(const r of x){if(!record(r)||!integer(r.revision,1)||!integer(r.target,1,r.revision)||!['create','save','undo','redo','restore'].includes(String(r.kind))||!text(r.kind)||!text(r.created)||rows.length&&r.revision>=rows[rows.length-1].revision)return null;rows.push({revision:r.revision,kind:r.kind,target:r.target,created:r.created});}return rows;
}
export function parseAsset(x:unknown):Asset|null{
 if(!record(x)||!ident(x.id)||!text(x.sha256)||!/^[a-f0-9]{64}$/.test(x.sha256)||!label(x.filename,180)||!integer(x.size,1,MAX_UPLOAD)||!(x.kind==='video'||x.kind==='image'||x.kind==='audio')||!integer(x.duration_ticks,x.kind==='image'?0:1,MAX_TIME)||x.kind==='image'&&x.duration_ticks!==0||!(x.width===null||integer(x.width,1,8192))||!(x.height===null||integer(x.height,1,8192))||!text(x.codec)||!text(x.created)||!record(x.license))return null;
 const l=x.license;if(!(l.status==='unknown'||l.status==='owned'||l.status==='licensed'||l.status==='public_domain'||l.status==='restricted')||!text(l.holder)||!text(l.reference)||!text(l.notes))return null;
 return {id:x.id,sha256:x.sha256,filename:x.filename,size:x.size,kind:x.kind,duration_ticks:x.duration_ticks,width:x.width,height:x.height,codec:x.codec,created:x.created,license:{status:l.status,holder:l.holder,reference:l.reference,notes:l.notes}};
}
export const parseAssets=(x:unknown)=>list(x,parseAsset);
export function projectName(v:string){if(!label(v))throw Error('Nom obligatoire, 120 caractères maximum, sans caractères de contrôle.');return v.trim();}
export function montageHref(id:string){if(!ident(id))throw Error('Projet invalide.');return '/studio/montage.html?project='+id;}
export const format=(d:Doc)=>d.settings.width===d.settings.height?'1:1':d.settings.width>d.settings.height?'16:9':'9:16';
export const duration=(d:Doc)=>Math.max(0,...d.tracks.flatMap(t=>t.clips.map(c=>c.start+c.duration)));
export function timeLabel(ticks:number){const s=Math.floor(ticks/TICKS);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');}
export function uploadValid(f:{name:string;size:number}){return label(f.name,180)&&!/[\\/:]/.test(f.name)&&/\.(mp4|mov|webm|mkv|wav|mp3|flac|png|jpe?g)$/i.test(f.name)&&integer(f.size,1,MAX_UPLOAD);}
export type Command={kind:'create';name:string;preset:Preset}|{kind:'duplicate';base:Project;name:string}|{kind:'rename';base:Project;name:string}|{kind:'archive';base:Project}|{kind:'attach';base:Project;assetId:string}|{kind:'undo'|'redo';base:Project}|{kind:'restore';base:Project;revision:number};
export function changedDoc(c:Extract<Command,{kind:'rename'|'archive'|'attach'}>):Doc{
 const d=structuredClone(c.base.document);
 if(c.kind==='rename')d.name=projectName(c.name);
 else if(c.kind==='archive')d.archived=!d.archived;
 else {if(!ident(c.assetId)||d.asset_ids.includes(c.assetId)||d.asset_ids.length>=500)throw Error('Association invalide.');d.asset_ids.push(c.assetId);}
 if(equal(d,c.base.document))throw Error('Aucun changement.');return d;
}
