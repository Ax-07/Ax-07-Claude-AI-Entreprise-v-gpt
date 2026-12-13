import type {AnimatedDoc} from './automation-document.ts';
export type DraftEntry={doc:AnimatedDoc;dirty:boolean};
export type Drafts=Record<string,DraftEntry>;
export function updateDraft(all:Drafts,key:string,doc:AnimatedDoc|null):Drafts{
 const next={...all};if(!key)return all;
 if(doc===null)delete next[key];else next[key]={doc,dirty:true};
 return next;
}
export function resolveDraft(all:Drafts,key:string,keep:boolean):Drafts{
 if(!all[key])return all;
 if(!keep)return updateDraft(all,key,null);
 return {...all,[key]:{...all[key],dirty:false}};
}
export function hasDrafts(all:Drafts){return Object.keys(all).length>0;}
