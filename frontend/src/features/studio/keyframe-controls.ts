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
 if(curve&&!['linear','hold'].includes(curve.interpolation))throw Error('Édition des tangentes non disponible dans cet inspecteur.');
 if(!s.atKey)return setKeyframe(doc,assets,id,param,head,s.value);
 const points=curve!.points.filter(p=>p.offset!==head-clip.start);
 return replaceEnvelope(doc,assets,id,param,points.length?{...curve!,points}:null);
}
