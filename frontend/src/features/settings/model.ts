import {record,validId} from '../missions/model.ts';
export const textLimits={name:120,trade_name:120,address:300,email:254,phone:40,vat_mention:200,vat_number:20,late_penalty:300,discount:120,mediator:200,mediator_url:254,insurance:300,cgv_url:254} as const;
export type TextKey=keyof typeof textLimits;
export type Clientele=''|'pro'|'particuliers'|'mixte';
export type Legal=Record<TextKey,string>&{siret:string;vat_exempt:boolean;vat_rate_bps:number;clientele:Clientele;payment_days:number;quote_validity_days:number};
export type Profile={legal:Legal;missing:string[];ready:boolean;clienteles:string[];default_vat_mention:string};
export type Rule={id:number;agent:string;rule:string;reason:string|null;created_at:string};
export type EngineConfig={provider:string;models:Record<string,string>;day_limit:number;month_limit:number;searches_limit:number};
const text=(v:unknown):v is string=>typeof v==='string';
const integer=(v:unknown,min:number,max:number):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=min&&v<=max;
const number=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
const clientele=(v:unknown):v is Clientele=>v===''||v==='pro'||v==='particuliers'||v==='mixte';
export function parseLegal(x:unknown):Legal|null{
  if(!record(x)||!text(x.siret)||typeof x.vat_exempt!=='boolean'||!clientele(x.clientele)||!integer(x.vat_rate_bps,0,10000)||!integer(x.payment_days,0,60)||!integer(x.quote_validity_days,0,365))return null;
  const fields={} as Record<TextKey,string>;
  for(const k of Object.keys(textLimits) as TextKey[]){const v=x[k];if(!text(v))return null;fields[k]=v;}
  return {...fields,siret:x.siret,vat_exempt:x.vat_exempt,vat_rate_bps:x.vat_rate_bps,clientele:x.clientele,payment_days:x.payment_days,quote_validity_days:x.quote_validity_days};
}
export function parseProfile(x:unknown):Profile|null{
  if(!record(x)||!Array.isArray(x.missing)||!x.missing.every(text)||typeof x.ready!=='boolean'||x.ready!==(x.missing.length===0)||!Array.isArray(x.clienteles)||x.clienteles.length!==3||!['pro','particuliers','mixte'].every(v=>x.clienteles instanceof Array&&x.clienteles.includes(v))||!text(x.default_vat_mention))return null;
  const legal=parseLegal(x.legal);return legal?{legal,missing:[...x.missing],ready:x.ready,clienteles:[...x.clienteles],default_vat_mention:x.default_vat_mention}:null;
}
export function parseRules(x:unknown):Rule[]|null{
  if(!Array.isArray(x))return null;const rows:Rule[]=[];
  for(const r of x){if(!record(r)||!validId(r.id)||!text(r.agent)||!text(r.rule)||!(r.reason===null||text(r.reason))||!text(r.created_at))return null;rows.push({id:r.id,agent:r.agent,rule:r.rule,reason:r.reason,created_at:r.created_at});}
  return new Set(rows.map(r=>r.id)).size===rows.length?rows:null;
}
export function parseEngine(x:unknown):EngineConfig|null{
  if(!record(x)||!text(x.provider)||!record(x.models)||!Object.values(x.models).every(text)||!record(x.budget)||!number(x.budget.day_limit)||!number(x.budget.month_limit)||!integer(x.budget.searches_limit,0,Number.MAX_SAFE_INTEGER))return null;
  return {provider:x.provider,models:Object.fromEntries(Object.entries(x.models)) as Record<string,string>,day_limit:x.budget.day_limit,month_limit:x.budget.month_limit,searches_limit:x.budget.searches_limit};
}
export type Draft=Omit<Legal,'vat_rate_bps'|'payment_days'|'quote_validity_days'>&{vat_rate_bps:string;payment_days:string;quote_validity_days:string};
export const toDraft=(l:Legal):Draft=>({...l,vat_rate_bps:String(l.vat_rate_bps/100),payment_days:String(l.payment_days),quote_validity_days:String(l.quote_validity_days)});
export function prepareLegal(reviewed:Profile,d:Draft){
  const legal=reviewed.legal;
  const next={...legal};
  for(const k of Object.keys(textLimits) as TextKey[]){
    const raw=d[k];
    if(!text(raw)||[...raw].length>textLimits[k]||/[\x00-\x1f]/.test(raw))throw new Error('Champ invalide : '+k);
    let v=raw.trim();
    if(k==='email'&&v&&!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(v))throw new Error('Email invalide.');
    if((k==='mediator_url'||k==='cgv_url')&&v&&!/^https:\/\/[^\s]+$/.test(v))throw new Error('Adresse web HTTPS requise.');
    if(k==='vat_number'&&v){v=v.replace(/ /g,'').toUpperCase();if(!/^FR[0-9A-Z]{2}[0-9]{9}$/.test(v))throw new Error('Numéro de TVA français invalide.');}
    next[k]=v;
  }
  const s=d.siret.replace(/[\s.]/g,'');if(s&&!/^(?:\d{9}|\d{14})$/.test(s))throw new Error('SIREN ou SIRET invalide.');
  next.siret=s;
  if(typeof d.vat_exempt!=='boolean'||!clientele(d.clientele))throw new Error('Régime ou clientèle invalide.');
  next.vat_exempt=d.vat_exempt;next.clientele=d.clientele;
  const vat=/^(\d{1,3})(?:[.,](\d{1,2}))?$/.exec(d.vat_rate_bps.trim());
  if(!vat)throw new Error('Taux TVA invalide (0 à 100 %, deux décimales maximum).');
  next.vat_rate_bps=Number(vat[1])*100+Number((vat[2]??'').padEnd(2,'0'));
  if(next.vat_rate_bps>10000)throw new Error('Taux TVA invalide.');
  for(const [k,max] of [['payment_days',60],['quote_validity_days',365]] as const){if(!/^\d{1,3}$/.test(d[k].trim())||!integer(Number(d[k]),0,max))throw new Error('Délai invalide : '+k);next[k]=Number(d[k]);}
  const changes=Object.fromEntries((Object.keys(legal) as (keyof Legal)[]).filter(k=>next[k]!==legal[k]).map(k=>[k,next[k]])) as Partial<Legal>;
  if(!Object.keys(changes).length)throw new Error('Aucun changement à enregistrer.');
  return {action:'profile' as const,reviewed,changes,expected:next};
}
export type ProfileIntent=ReturnType<typeof prepareLegal>;
export type RuleIntent={action:'remove';reviewed:Rule};
export type Intent=ProfileIntent|RuleIntent;
export const same=(a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);
