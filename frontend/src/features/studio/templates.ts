import {record} from '../missions/model.ts';
import {ident,parseDoc,projectName,equal,type Asset,type Doc,type Project} from './model.ts';
import {validCaption} from './effects.ts';
export const categories=['entreprise','social','produit','autre'] as const;
export type Category=typeof categories[number];
export const categoryLabels:Record<Category,string>={entreprise:'Entreprise',social:'Réseaux sociaux',produit:'Produit',autre:'Autre'};
export const category=(v:unknown):v is Category=>categories.some(c=>c===v);
const int=(v:unknown,min:number,max:number):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max;
export const version=(v:unknown):v is number=>int(v,1,50);
const str=(v:unknown):v is string=>typeof v==='string';
export const rights=(a:Asset)=>['owned','licensed','public_domain'].includes(a.license.status);
export type Summary={template_id:string;version:number;name:string;category:Category;source_project:string;source_revision:number;created:string;parameter_count:number};
type MediaSpec={key:string;kind:'media';label:string;asset_kind:Asset['kind'];default:string};
type TextSpec={key:string;kind:'text';label:string;default:string};
type IntSpec={key:string;kind:'integer';label:string;min:number;max:number;default:number};
export type Spec=MediaSpec|TextSpec|IntSpec;
export type Template=Summary&{document:Doc;parameters:Spec[]};
export function parseSummary(x:unknown):Summary|null{
 if(!record(x)||!ident(x.template_id)||!version(x.version)||!str(x.name)||!category(x.category)||!ident(x.source_project)||!int(x.source_revision,1,Number.MAX_SAFE_INTEGER)||!str(x.created)||!int(x.parameter_count,0,216))return null;
 return {template_id:x.template_id,version:x.version,name:x.name,category:x.category,source_project:x.source_project,source_revision:x.source_revision,created:x.created,parameter_count:x.parameter_count};
}
export function parseList(x:unknown,tid?:string):Summary[]|null{
 if(!Array.isArray(x)||x.length>(tid?50:100))return null;const rows=x.map(parseSummary);
 if(rows.some(r=>!r||tid&&r.template_id!==tid)||new Set(rows.map(r=>tid?r?.version:r?.template_id)).size!==rows.length)return null;
 return rows as Summary[];
}
const bounds:Record<string,[number,number]>={volume:[0,100],gain_db:[-24,12],opacity:[0,100],scale:[25,200]};
export function parseTemplate(x:unknown):Template|null{
 const s=parseSummary(x);if(!s||!record(x)||!Array.isArray(x.parameters)||x.parameters.length!==s.parameter_count)return null;
 const doc=parseDoc(x.document);if(!doc||doc.archived||doc.asset_ids.length>24||doc.tracks.reduce((n,t)=>n+t.clips.length,0)>48)return null;
 const clips=doc.tracks.flatMap(t=>t.clips),parameters:Spec[]=[];
 for(const p of x.parameters){
  if(!record(p)||!str(p.key)||!str(p.label))return null;
  if(p.kind==='media'&&ident(p.default)&&p.key==='media_'+p.default&&doc.asset_ids.includes(p.default)&&(p.asset_kind==='image'||p.asset_kind==='audio'||p.asset_kind==='video'))parameters.push({key:p.key,kind:'media',label:p.label,asset_kind:p.asset_kind,default:p.default});
  else if(p.kind==='text'&&validCaption(p.default)&&clips.some(c=>c.asset_id===null&&p.key==='text_'+c.id&&c.text===p.default))parameters.push({key:p.key,kind:'text',label:p.label,default:p.default});
  else if(p.kind==='integer'){
   const m=/^(volume|gain_db|opacity|scale)_([a-f0-9]{32})$/.exec(p.key);if(!m)return null;
   const c=clips.find(c=>c.id===m[2]&&c.asset_id!==null),[lo,hi]=bounds[m[1]];
   if(!c||p.min!==lo||p.max!==hi||!int(p.default,lo,hi)||p.default!==(c.effects?.[m[1]]??(m[1]==='gain_db'?0:100)))return null;
   parameters.push({key:p.key,kind:'integer',label:p.label,min:lo,max:hi,default:p.default});
  }else return null;
 }
 if(new Set(parameters.map(p=>p.key)).size!==parameters.length)return null;
 return {...s,document:doc,parameters};
}
export function templateValues(t:Template,draft:Record<string,string>,assets:Map<string,Asset>){
 if(!parseTemplate(t)||Object.keys(draft).some(k=>!t.parameters.some(p=>p.key===k)))throw Error('Paramètres inconnus.');
 const values:Record<string,string|number>={},ids=new Set<string>();
 for(const p of t.parameters){
  const raw=draft[p.key]??String(p.default);let v:string|number=raw;
  if(p.kind==='integer'){if(!/^-?\d+$/.test(raw)||!int(Number(raw),p.min,p.max))throw Error('Valeur hors limites : '+p.label);v=Number(raw);}
  else if(p.kind==='text'){if(!validCaption(raw))throw Error('Texte invalide : '+p.label);}
  else {const a=assets.get(raw);if(!a||!rights(a)||a.kind!==p.asset_kind)throw Error('Média ou droits incompatibles : '+p.label);ids.add(raw);}
  if(v!==p.default)values[p.key]=v;
 }
 if([...ids].reduce((n,id)=>n+assets.get(id)!.size,0)>512*1024*1024)throw Error('Quota de sources dépassé.');
 return values;
}
export function captureData(p:Project,name:string,group:Category){
 if(!parseDoc(p.document)||p.document.archived||!ident(p.id)||!int(p.revision,1,Number.MAX_SAFE_INTEGER)||!category(group))throw Error('Source ou catégorie invalide.');
 return {project_id:p.id,expected_revision:p.revision,name:projectName(name),category:group};
}
export type TemplateCommand={kind:'capture';project:Project;name:string;category:Category;head?:Summary}|{kind:'duplicate';template:Template;name:string}|{kind:'instantiate';template:Template;name:string;draft:Record<string,string>};
export function sameTemplate(a:Template,b:Template){return equal(a,b);}
