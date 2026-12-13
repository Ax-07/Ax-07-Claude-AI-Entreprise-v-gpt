/** Isolated candidate v3 document adapter. Production parseDoc remains v1/v2. */
import {parseDoc,type Doc,type Clip,type Track,type Asset} from './model.ts';
import {validCurve,upsertPoint,evaluate,UNIT,MAX_DOCUMENT_POINTS,type Curve,type Parameter} from './automation-curves.ts';
import {defaults,validEffects} from './effects.ts';
export type Envelopes=Partial<Record<Parameter,Curve>>;
export type AnimatedClip=Clip&{automation?:Envelopes};
export type AnimatedTrack=Omit<Track,'clips'>&{clips:AnimatedClip[]};
export type AnimatedDoc=Omit<Doc,'schema_version'|'tracks'>&{schema_version:3;tracks:AnimatedTrack[]};
const record=(v:unknown):v is Record<string,unknown>=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const visual=['x','y','scale','opacity'] as const;
const audio=['volume','gain_db'] as const;
export function allowedParameters(track:Track['type'],kind:Asset['kind']):readonly Parameter[]{
 if(['video','image','overlay'].includes(track)&&['video','image'].includes(kind))return visual;
 if(['audio','music','narration'].includes(track)&&kind==='audio')return audio;
 return [];
}
export function parseAnimatedDoc(value:unknown,assets:Map<string,Asset>):AnimatedDoc|null{
 if(!record(value)||value.schema_version!==3||!Array.isArray(value.tracks))return null;
 // Reject over-budget JSON before cloning. Python ensure_ascii counts UTF-16 escapes.
 try{const raw=JSON.stringify(value);if(!raw||raw.replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0')).length>80000)return null;}catch{return null;}
 const base=structuredClone(value);base.schema_version=2;
 let count=0;
 if(!Array.isArray(base.tracks))return null;
 for(const track of base.tracks){
  if(!record(track)||!Array.isArray(track.clips))return null;
  for(const clip of track.clips){
   if(!record(clip))return null;
   const asset=typeof clip.asset_id==='string'?assets.get(clip.asset_id):undefined;
   if(clip.asset_id!==null){
    if(!asset||!validEffects(clip.effects??{},typeof clip.duration==='number'?clip.duration:0,asset.kind))return null;
    const compatible=track.type==='image'?asset.kind==='image':['video','overlay'].includes(String(track.type))?asset.kind!=='audio':['audio','music','narration'].includes(String(track.type))&&asset.kind==='audio';
    if(!compatible||typeof clip.source_in!=='number'||typeof clip.duration!=='number'||(asset.kind==='image'?clip.source_in!==0:clip.source_in+clip.duration>asset.duration_ticks))return null;
   }
   if(!Object.hasOwn(clip,'automation'))continue;
   if(!asset||!record(clip.automation)||!Object.keys(clip.automation).length||typeof clip.duration!=='number')return null;
   const allowed=allowedParameters(track.type as Track['type'],asset.kind);
   for(const [key,curve] of Object.entries(clip.automation)){
    if(!allowed.includes(key as Parameter)||!validCurve(curve,clip.duration,key as Parameter))return null;
    count+=curve.points.length;if(count>MAX_DOCUMENT_POINTS)return null;
   }
   delete clip.automation;
  }
 }
 const parsed=parseDoc(base);
 if(!parsed||parsed.asset_ids.some(id=>!assets.has(id)))return null;
 return structuredClone(value) as unknown as AnimatedDoc;
}
export function candidateDocument(base:Doc,assets:Map<string,Asset>):AnimatedDoc{
 const next=parseAnimatedDoc({...base,schema_version:3},assets);
 if(!next)throw Error('Document candidat invalide.');
 return next;
}
export function effectiveValue(clip:AnimatedClip,param:Parameter,offset:number){
 if(!Number.isSafeInteger(offset)||offset<0||offset>clip.duration)throw Error('Temps local invalide.');
 const curve=clip.automation?.[param];return curve?evaluate(curve,offset)/UNIT:clip.effects?.[param]??defaults[param];
}
/** Atomic local edit; not connected to the production API. */
export function replaceEnvelope(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,param:Parameter,curve:Curve|null):AnimatedDoc{
 const next=parseAnimatedDoc(doc,assets);if(!next||next.archived)throw Error('Projet invalide ou archivé.');
 for(const track of next.tracks)for(const clip of track.clips){
  if(clip.id!==id)continue;
  const asset=clip.asset_id&&assets.get(clip.asset_id);
  if(track.locked||!asset||!allowedParameters(track.type,asset.kind).includes(param))throw Error('Automation incompatible ou piste verrouillée.');
  const envelopes={...clip.automation};
  if(curve===null)delete envelopes[param];else envelopes[param]=structuredClone(curve);
  if(Object.keys(envelopes).length)clip.automation=envelopes;else delete clip.automation;
  const checked=parseAnimatedDoc(next,assets);if(!checked)throw Error('Automation hors limites.');
  return checked;
 }
 throw Error('Clip introuvable.');
}
export function setKeyframe(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,param:Parameter,head:number,value:number):AnimatedDoc{
 const clip=doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id);
 if(!clip||!Number.isSafeInteger(head)||head<clip.start||head>=clip.start+clip.duration||!Number.isFinite(value))throw Error('Tête hors clip.');
 const step=240000*doc.settings.fps_den/doc.settings.fps_num;
 if(!Number.isSafeInteger(step)||head%step!==0)throw Error('Tête hors grille.');
 const curve=upsertPoint(clip.automation?.[param],head-clip.start,Math.round(value*UNIT),clip.duration,param);
 return replaceEnvelope(doc,assets,id,param,curve);
}
