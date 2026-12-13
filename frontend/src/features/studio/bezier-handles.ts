import {UNIT,HANDLE_UNIT,validCurve,type Curve,type Parameter,type Segment} from './automation-curves.ts';
import {replaceEnvelope,type AnimatedClip,type AnimatedDoc} from './automation-document.ts';
import type {Asset} from './model.ts';
export type Side='in'|'out';
export type Handle={offset:number;side:Side;x:number;y:number;anchorX:number;anchorY:number};
export function convertInterpolation(curve:Curve,mode:Segment):Curve{
 if(curve.interpolation===mode)return curve;
 return {interpolation:mode,points:curve.points.map(p=>mode==='bezier'?{offset:p.offset,value:p.value,in_value:p.in_value??p.value,out_value:p.out_value??p.value,...(p.in_time===undefined?{}:{in_time:p.in_time}),...(p.out_time===undefined?{}:{out_time:p.out_time})}:{offset:p.offset,value:p.value})};
}
export function spatialHandles(clip:AnimatedClip,offset:number):Handle[]{
 const x=clip.automation?.x,y=clip.automation?.y;
 if(!x||!y||x.interpolation!=='bezier'||y.interpolation!=='bezier')return [];
 // A spatial control polygon is exact only with identical segment times and parameterization.
 if(x.points.length!==y.points.length||x.points.some((p,i)=>p.offset!==y.points[i].offset||(p.in_time??HANDLE_UNIT/3)!==(y.points[i].in_time??HANDLE_UNIT/3)||(p.out_time??HANDLE_UNIT/3)!==(y.points[i].out_time??HANDLE_UNIT/3)))return [];
 const i=x.points.findIndex(p=>p.offset===offset);if(i<0)return [];
 const a=x.points[i],b=y.points[i];
 return (['in','out'] as const).filter(s=>s==='in'?i>0:i<x.points.length-1).map(side=>({offset,side,x:a[side==='in'?'in_value':'out_value']!/UNIT,y:b[side==='in'?'in_value':'out_value']!/UNIT,anchorX:a.value/UNIT,anchorY:b.value/UNIT}));
}
export function moveSpatialHandle(clip:AnimatedClip,offset:number,side:Side,x:number,y:number):AnimatedClip{
 if(!spatialHandles(clip,offset).some(h=>h.side===side)||![x,y].every(v=>Number.isFinite(v)&&v>=-100&&v<=100))throw Error('Tangente spatiale incompatible.');
 const automation={...clip.automation};
 for(const param of ['x','y'] as const){
  const curve=automation[param]!,key=side==='in'?'in_value':'out_value',value=Math.round((param==='x'?x:y)*UNIT);
  const next={...curve,points:curve.points.map(p=>p.offset===offset?{...p,[key]:value}:p)};
  if(!validCurve(next,clip.duration,param))throw Error('Tangente invalide.');
  automation[param]=next;
 }
 return {...clip,automation};
}
export function commitSpatialHandle(doc:AnimatedDoc,assets:Map<string,Asset>,id:string,offset:number,side:Side,x:number,y:number){
 const clip=doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id);if(!clip)throw Error('Clip introuvable.');
 const next=moveSpatialHandle(clip,offset,side,x,y);
 return replaceEnvelope(replaceEnvelope(doc,assets,id,'x',next.automation!.x!),assets,id,'y',next.automation!.y!);
}
