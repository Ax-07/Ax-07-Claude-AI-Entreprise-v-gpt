/** Candidate-only montage commands. Reuse production v2 checks, then restore curves. */
import {editDoc,type Edit} from './timeline.ts';
import {parseAnimatedDoc,type AnimatedDoc,type AnimatedClip,type Envelopes} from './automation-document.ts';
import {sliceCurve,type Parameter} from './automation-curves.ts';
import type {Asset,Doc} from './model.ts';
export function reframeAutomation(source:AnimatedClip,target:AnimatedClip,offset:number):AnimatedClip{
 const next=structuredClone(target);
 if(!source.automation){delete next.automation;return next;}
 const curves:Envelopes={};
 for(const [key,curve] of Object.entries(source.automation)){
  const param=key as Parameter;
  curves[param]=sliceCurve(curve,source.duration,offset,target.duration,param);
 }
 next.automation=curves;return next;
}
/** For stills, a trim's explicit local offset is required; moves use zero. */
export function editAnimatedDoc(base:AnimatedDoc,assets:Map<string,Asset>,op:Edit,stillOffset?:number):{document:AnimatedDoc;selected:string|null}{
 const valid=parseAnimatedDoc(base,assets);if(!valid)throw Error('Document candidat invalide.');
 const originals=new Map(valid.tracks.flatMap(t=>t.clips.map(c=>[c.id,c] as const)));
 const stripped:Doc={...valid,schema_version:2,tracks:valid.tracks.map(t=>({...t,clips:t.clips.map(({automation,...c})=>c)}))};
 const cleanOp:Edit=op.kind==='paste'?{...op,items:op.items.map(({trackId,clip})=>{const {automation,...c}=clip as AnimatedClip;return {trackId,clip:c};})}:op;
 const result=editDoc(stripped,assets,cleanOp);
 const pasted=new Map(op.kind==='paste'?op.items.map(i=>[i.clip.id,i.clip as AnimatedClip]):[]);
 const document:AnimatedDoc={...result.document,schema_version:3,tracks:result.document.tracks.map(t=>({...t,clips:t.clips.map(c=>{
  const splitRight=op.kind==='split'&&c.id===op.newId;
  const source=splitRight?originals.get(op.id):originals.get(c.id)??pasted.get(c.id);
  if(!source?.automation)return c;
  const still=source.asset_id!==null&&assets.get(source.asset_id)?.kind==='image';
  let offset=splitRight?c.start-source.start:c.source_in-source.source_in;
  if(still&&!splitRight){
   offset=0;
   if(op.kind==='update'&&op.id===c.id&&c.duration!==source.duration){
    if(stillOffset===undefined)throw Error('Décalage local du trim image requis.');
    offset=stillOffset;
   }
  }
  return reframeAutomation(source,c,offset);
 })}))};
 const checked=parseAnimatedDoc(document,assets);if(!checked)throw Error('Montage animé hors limites.');
 return {document:checked,selected:result.selected};
}
