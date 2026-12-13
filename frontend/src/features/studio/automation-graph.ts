import {BOUNDS,UNIT,HANDLE_UNIT,type Curve,type Parameter,type Point,validCurve} from './automation-curves.ts';
export function graphPosition(x:number,y:number,width:number,height:number,start:number,duration:number,step:number,param:Parameter){
 if(![x,y,width,height,start,duration,step].every(Number.isFinite)||width<=0||height<=0||duration<=0||!Number.isSafeInteger(step)||step<=0)throw Error('Grille indisponible.');
 const first=Math.ceil(start/step)*step,last=Math.ceil((start+duration)/step)*step-step;
 if(first>last)throw Error('Clip hors grille.');
 const head=Math.max(first,Math.min(last,Math.round((start+Math.max(0,Math.min(1,x/width))*duration)/step)*step));
 const [lo,hi]=BOUNDS[param];
 return {offset:head-start,value:Math.round((hi-Math.max(0,Math.min(1,y/height))*(hi-lo))*UNIT)};
}
export function moveGraphPoint(curve:Curve,old:number,point:Point,duration:number,param:Parameter):Curve{
 const i=curve.points.findIndex(p=>p.offset===old);
 if(i<0)throw Error('Image clé introuvable.');
 if((i>0&&point.offset<=curve.points[i-1].offset)||(i+1<curve.points.length&&point.offset>=curve.points[i+1].offset))throw Error('Une image clé ne peut pas traverser sa voisine.');
 const original=curve.points[i],[lo,hi]=BOUNDS[param];
 const shift=(v:number)=>Math.max(lo*UNIT,Math.min(hi*UNIT,v+point.value-original.value));
 const next={...curve,points:curve.points.map((p,j)=>j===i?{...p,offset:point.offset,value:point.value,...(p.in_value===undefined?{}:{in_value:shift(p.in_value)}),...(p.out_value===undefined?{}:{out_value:shift(p.out_value)})}:{...p})};
 if(!validCurve(next,duration,param))throw Error('Image clé hors limites.');
 return next;
}
export function graphPath(curve:Curve|undefined,base:number,duration:number,param:Parameter,width:number,height:number){
 const [lo,hi]=BOUNDS[param],x=(v:number)=>v*width/duration,y=(v:number)=>(hi-v/UNIT)*height/(hi-lo);
 if(!curve)return 'M0 '+y(base*UNIT)+'H'+width;
 const pts=curve.points;
 let d='M0 '+y(pts[0].value)+'H'+x(pts[0].offset);
 for(let i=1;i<pts.length;i++){
  const a=pts[i-1],b=pts[i],mode=curve.interpolation==='mixed'?a.segment:curve.interpolation;
  if(mode==='hold')d+='H'+x(b.offset)+'V'+y(b.value);
  else if(mode==='bezier'){
   const span=b.offset-a.offset;
   d+='C'+x(a.offset+span*(a.out_time??HANDLE_UNIT/3)/HANDLE_UNIT)+' '+y(a.out_value!)+' '+x(b.offset-span*(b.in_time??HANDLE_UNIT/3)/HANDLE_UNIT)+' '+y(b.in_value!)+' '+x(b.offset)+' '+y(b.value);
  }else d+='L'+x(b.offset)+' '+y(b.value);
 }
 return d+'H'+width;
}

export type GraphSide='in'|'out';
export function graphHandles(curve:Curve,offset:number){
 const i=curve.points.findIndex(p=>p.offset===offset);
 if(i<0)return [];
 const p=curve.points[i],mode=(j:number)=>curve.interpolation==='mixed'?curve.points[j].segment:curve.interpolation;
 const result:{side:GraphSide;offset:number;value:number}[]=[];
 if(i>0&&mode(i-1)==='bezier')result.push({side:'in',offset:p.offset-(p.offset-curve.points[i-1].offset)*(p.in_time??HANDLE_UNIT/3)/HANDLE_UNIT,value:p.in_value!});
 if(i+1<curve.points.length&&mode(i)==='bezier')result.push({side:'out',offset:p.offset+(curve.points[i+1].offset-p.offset)*(p.out_time??HANDLE_UNIT/3)/HANDLE_UNIT,value:p.out_value!});
 return result;
}
/** Free temporal tangents, bounded by the opposite handle so time stays monotonic. */
export function moveGraphHandle(curve:Curve,anchor:number,side:GraphSide,offset:number,value:number,duration:number,param:Parameter):Curve{
 if(!Number.isFinite(offset)||!Number.isFinite(value)||!graphHandles(curve,anchor).some(h=>h.side===side))throw Error('Tangente indisponible.');
 const i=curve.points.findIndex(p=>p.offset===anchor),p=curve.points[i],other=curve.points[i+(side==='in'?-1:1)];
 const span=Math.abs(other.offset-p.offset);
 const fraction=(side==='in'?p.offset-offset:offset-p.offset)/span;
 const limit=HANDLE_UNIT-(side==='in'?other.out_time??HANDLE_UNIT/3:other.in_time??HANDLE_UNIT/3);
 const time=Math.max(0,Math.min(limit,Math.round(fraction*HANDLE_UNIT)));
 const [lo,hi]=BOUNDS[param],v=Math.max(lo*UNIT,Math.min(hi*UNIT,Math.round(value)));
 const next={...curve,points:curve.points.map((q,j)=>j===i?{...q,[side+'_time']:time,[side+'_value']:v}:{...q})};
 if(!validCurve(next,duration,param))throw Error('Tangente hors limites.');
 return next;
}
/** Smoothstep preset encoded using the existing canonical Bezier schema. */
export function smoothGraph(curve:Curve):Curve{
 return {interpolation:'bezier',points:curve.points.map(p=>({offset:p.offset,value:p.value,in_value:p.value,out_value:p.value,in_time:HANDLE_UNIT/3,out_time:HANDLE_UNIT/3}))};
}
