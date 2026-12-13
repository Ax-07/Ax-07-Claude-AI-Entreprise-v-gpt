import {effectiveValue,type AnimatedClip} from './automation-document.ts';
import {evaluate,type Curve} from './automation-curves.ts';
export type TrajectoryPoint={offset:number;x:number;y:number;keyX:boolean;keyY:boolean};
export type Trajectory={segments:TrajectoryPoint[][];keys:TrajectoryPoint[];current:TrajectoryPoint|null};
function leftLimit(curve:Curve|undefined,offset:number,value:number){
 if(!curve)return value;
 const i=curve.points.findIndex(p=>p.offset===offset);
 if(i<=0)return value;
 const p=curve.points[i-1];
 return (curve.interpolation==='mixed'?p.segment:curve.interpolation)==='hold'?p.value/1000:value;
}
/** Sample continuous pieces independently, never connect a hold jump. */
export function trajectory(clip:AnimatedClip,head:number,w:number,h:number):Trajectory|null{
 const x=clip.automation?.x,y=clip.automation?.y;
 if(!x&&!y||!Number.isFinite(w)||!Number.isFinite(h)||w<=0||h<=0)return null;
 const xs=new Set(x?.points.map(p=>p.offset)),ys=new Set(y?.points.map(p=>p.offset));
 const times=[...new Set([...xs,...ys,0,clip.duration])].sort((a,b)=>a-b);
 function point(offset:number,left=false):TrajectoryPoint{
  const vx=x?evaluate(x,offset)/1000:effectiveValue(clip,'x',0);
  const vy=y?evaluate(y,offset)/1000:effectiveValue(clip,'y',0);
  return {offset,x:w*(.5+(left?leftLimit(x,offset,vx):vx)/100),y:h*(.5+(left?leftLimit(y,offset,vy):vy)/100),keyX:xs.has(offset),keyY:ys.has(offset)};
 }
 const segments:TrajectoryPoint[][]=[];
 for(let i=1;i<times.length;i++){
  const a=times[i-1],b=times[i],steps=Math.min(24,b-a);
  segments.push(Array.from({length:steps+1},(_,j)=>point(a+Math.round((b-a)*j/steps),j===steps)));
 }
 const offset=head-clip.start;
 return {segments,keys:times.filter(t=>xs.has(t)||ys.has(t)).map(t=>point(t)),
  current:Number.isSafeInteger(offset)&&offset>=0&&offset<clip.duration?point(offset):null};
}
