/** Pure candidate keyframe controls; no production API writes. */
import {effectiveValue,replaceEnvelope,setKeyframe,type AnimatedDoc,type AnimatedClip} from './automation-document.ts';
import {type Parameter} from './automation-curves.ts';
import type {Asset} from './model.ts';
export function keyframeState(clip:AnimatedClip,param:Parameter,head:number,step:number){
 const offset=head-clip.start,points=clip.automation?.[param]?.points??[];
 const active=Number.isSafeInteger(step)&&step>0&&Number.isSafeInteger(head)&&head%step===0&&offset>=0&&offset<clip.duration;
 const navigable=points.map(p=>clip.start+p.offset).filter(p=>p%step===0&&p>=clip.start&&p<clip.start+clip.duration);
 return {active,hasCurve:points.length>0,atKey:points.some(p=>p.offset===offset),count:points.length,
  previous:navigable.filter(p=>p<head).at(-1)??null,next:navigable.find(p=>p>head)??null,
  value:effectiveValue(clip,param,Math.max(0,Math.min(clip.duration,Number.isSafeInteger(offset)?offset:0)))};
}
export function toggleKeyframe(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,param:Parameter,head:number){
 const clip=doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id);
 if(!clip)throw Error('Clip introuvable.');
 const s=keyframeState(clip,param,head,240000*doc.settings.fps_den/doc.settings.fps_num);
 if(!s.active)throw Error('Place la tête sur une image du clip.');
 const curve=clip.automation?.[param];
 if(curve&&!['linear','hold'].includes(curve.interpolation))throw Error('Ajout ou suppression sur Bézier : repasse en linéaire avant cette opération.');
 if(!s.atKey)return setKeyframe(doc,assets,id,param,head,s.value);
 const points=curve!.points.filter(p=>p.offset!==head-clip.start);
 return replaceEnvelope(doc,assets,id,param,points.length?{...curve!,points}:null);
}

/** Auto mode only keys explicitly changed properties. Manual mode edits existing keys only.
 * A first key keeps the evaluated value before the edit at the start of the clip.
 * All edits are atomic to the caller; an invalid property never publishes a partial draft.
 */
export function applyKeyframeValues(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,head:number,values:Partial<Record<Parameter,number>>,auto:boolean):AnimatedDoc{
 const clip=doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id);
 if(!clip)throw Error('Clip introuvable.');
 const step=240000*doc.settings.fps_den/doc.settings.fps_num;
 let next=doc;
 for(const [key,value] of Object.entries(values)){
  const param=key as Parameter;
  if(!['x','y','scale','opacity','volume','gain_db'].includes(param)||typeof value!=='number'||!Number.isFinite(value))throw Error('Valeur d’automation invalide.');
  const s=keyframeState(clip,param,head,step);
  if(!s.active)throw Error('Place la tête sur une image du clip.');
  if(!auto&&!s.atKey)throw Error('Ajoute une image clé ou active Auto Keyframe.');
  if(Math.round(s.value*1000)===Math.round(value*1000))continue;
  if(auto&&!s.hasCurve&&head>clip.start){
   // Anchor the existing static value at local zero, even when clip start is off-grid.
   next=replaceEnvelope(next,assets,id,param,{interpolation:'linear',points:[{offset:0,value:Math.round(effectiveValue(clip,param,0)*1000)}]});
  }
  next=setKeyframe(next,assets,id,param,head,value);
 }
 return next;
}
