import {effectiveValue,replaceEnvelope,type AnimatedClip,type AnimatedDoc} from './automation-document.ts';
import {UNIT,upsertPoint,validCurve,type Curve} from './automation-curves.ts';
import type {Asset} from './model.ts';
export type XY={x:number;y:number};
const bounded=(v:number)=>Math.max(-100,Math.min(100,v));
export function trajectoryDelta(initial:XY,dx:number,dy:number,w:number,h:number):XY{
 if(![initial.x,initial.y,dx,dy,w,h].every(Number.isFinite)||w<=0||h<=0)throw Error('Coordonnées invalides.');
 return {x:Math.round(bounded(initial.x+dx/w*100)*UNIT)/UNIT,y:Math.round(bounded(initial.y+dy/h*100)*UNIT)/UNIT};
}
export function moveTrajectoryClip(clip:AnimatedClip,offset:number,value:XY):AnimatedClip{
 if(!Number.isSafeInteger(offset)||offset<0||offset>=clip.duration||
 !['x','y'].some(k=>clip.automation?.[k as 'x'|'y']?.points.some(p=>p.offset===offset)))throw Error('Image clé de trajectoire introuvable.');
 const automation={...clip.automation};
 for(const param of ['x','y'] as const){
  const v=value[param],curve=automation[param],old=effectiveValue(clip,param,offset);
  if(!Number.isFinite(v)||v< -100||v>100)throw Error('Position hors limites.');
  if(Math.round(old*UNIT)===Math.round(v*UNIT))continue;
  const milli=Math.round(v*UNIT),existing=curve?.points.find(p=>p.offset===offset);
  if(curve&&(curve.interpolation==='bezier'||curve.interpolation==='mixed')){
   if(!existing)throw Error('Ajoute une clé sur cet axe avant de déplacer une courbe à tangentes.');
   const shift=(n:number)=>Math.max(-100*UNIT,Math.min(100*UNIT,n+milli-existing.value));
   const next:Curve={...curve,points:curve.points.map(p=>p.offset===offset?{...p,value:milli,in_value:shift(p.in_value!),out_value:shift(p.out_value!)}:p)};
   if(!validCurve(next,clip.duration,param))throw Error('Courbe invalide.');
   automation[param]=next;
  }else{
   // Preserve the static value before the first edited position on a new axis.
   const base=curve??(offset>0?{interpolation:'linear' as const,points:[{offset:0,value:Math.round(old*UNIT)}]}:undefined);
   automation[param]=upsertPoint(base,offset,milli,clip.duration,param);
  }
 }
 return {...clip,automation};
}
export function moveTrajectoryPoint(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,offset:number,value:XY):AnimatedDoc{
 const track=doc.tracks.find(t=>t.clips.some(c=>c.id===id)),clip=track?.clips.find(c=>c.id===id);
 if(!clip||!track||track.locked||track.hidden||doc.archived)throw Error('Clip non modifiable.');
 const next=moveTrajectoryClip(clip,offset,value);
 let result=doc;
 for(const p of ['x','y'] as const){
  const curve=next.automation?.[p];
  if(curve&&curve!==clip.automation?.[p])result=replaceEnvelope(result,assets,id,p,curve);
 }
 return result;
}
