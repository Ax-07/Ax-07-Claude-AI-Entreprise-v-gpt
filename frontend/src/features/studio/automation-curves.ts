/** Candidate v3 curve evaluator. No production document schema change. */
export const UNIT=1000,HANDLE_UNIT=3000000000,MAX_POINTS=64,MAX_DOCUMENT_POINTS=512;
export const BOUNDS={x:[-100,100],y:[-100,100],scale:[25,200],opacity:[0,100],volume:[0,100],gain_db:[-24,12]} as const;
export type Parameter=keyof typeof BOUNDS;
export type Segment='linear'|'hold'|'bezier';
export type Point={offset:number;value:number;in_value?:number;out_value?:number;in_time?:number;out_time?:number;segment?:Segment};
export type Curve={interpolation:Segment|'mixed';points:Point[]};
const DEFAULT_HANDLE=HANDLE_UNIT/3;
const integer=(v:unknown,lo:number,hi:number):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=lo&&v<=hi;
const record=(v:unknown):v is Record<string,unknown>=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const segment=(v:unknown):v is Segment=>v==='linear'||v==='hold'||v==='bezier';
function mode(c:Curve,p:Point):Segment{return c.interpolation==='mixed'?p.segment!:c.interpolation;}
export function validCurve(value:unknown,duration:number,param:Parameter):value is Curve{
 if(!Object.hasOwn(BOUNDS,param)||!integer(duration,1,6*3600*240000)||!record(value)||Object.keys(value).sort().join(' ')!=='interpolation points'||!(segment(value.interpolation)||value.interpolation==='mixed')||!Array.isArray(value.points)||value.points.length<1||value.points.length>MAX_POINTS)return false;
 const [lo,hi]=BOUNDS[param];let previous=-1;
 const bezier=value.interpolation==='bezier'||value.interpolation==='mixed';
 for(const p of value.points){
  if(!record(p)||!integer(p.offset,0,duration)||p.offset<=previous||!integer(p.value,lo*UNIT,hi*UNIT))return false;
  const keys=['offset','value',...(bezier?['in_value','out_value']:[]),...(value.interpolation==='mixed'?['segment']:[])];
  if(bezier){if(!integer(p.in_value,lo*UNIT,hi*UNIT)||!integer(p.out_value,lo*UNIT,hi*UNIT))return false;for(const k of ['in_time','out_time'])if(Object.hasOwn(p,k)){if(!integer(p[k],0,HANDLE_UNIT))return false;keys.push(k);}}
  if(value.interpolation==='mixed'&&!segment(p.segment))return false;
  if(Object.keys(p).sort().join(' ')!==keys.sort().join(' '))return false;
  previous=p.offset;
 }
 const c=value as unknown as Curve;
 return c.points.slice(1).every((p,i)=>mode(c,c.points[i])!=='bezier'||(c.points[i].out_time??DEFAULT_HANDLE)+(p.in_time??DEFAULT_HANDLE)<=HANDLE_UNIT);
}
function cubic(a:number,b:number,c:number,d:number,t:number){const s=1-t;return s*s*s*a+3*s*s*t*b+3*s*t*t*c+t*t*t*d;}
function timeParameter(l:Point,r:Point,ratio:number){
 const a=l.out_time??DEFAULT_HANDLE,b=r.in_time??DEFAULT_HANDLE;
 if((a===DEFAULT_HANDLE&&b===DEFAULT_HANDLE)||ratio<=0||ratio>=1)return ratio;
 let lo=0,hi=1;
 for(let i=0;i<52;i++){const t=(lo+hi)/2;if(cubic(0,a/HANDLE_UNIT,1-b/HANDLE_UNIT,1,t)<ratio)lo=t;else hi=t;}
 return (lo+hi)/2;
}
/** Result in thousandths, matching Python candidate v3. */
export function evaluate(c:Curve,offset:number):number{
 const p=c.points;if(offset<=p[0].offset)return p[0].value;
 for(let i=1;i<p.length;i++){
  const l=p[i-1],r=p[i];if(offset>=r.offset)continue;
  const ratio=(offset-l.offset)/(r.offset-l.offset),m=mode(c,l);
  if(m==='hold')return l.value;
  if(m==='bezier')return cubic(l.value,l.out_value!,r.in_value!,r.value,timeParameter(l,r,ratio));
  return l.value+(r.value-l.value)*ratio;
 }
 return p[p.length-1].value;
}
/** Create or replace a keyframe on a linear/hold curve, without mutating input. */
export function upsertPoint(curve:Curve|undefined,offset:number,value:number,duration:number,param:Parameter):Curve{
 if(curve&&!validCurve(curve,duration,param))throw Error('Courbe non compatible avec cette commande.');
 if(curve&&(curve.interpolation==='bezier'||curve.interpolation==='mixed')){
  const old=curve.points.find(p=>p.offset===offset);
  if(!old)throw Error('Insertion sur Bézier : découpe de segment non disponible.');
  const [lo,hi]=BOUNDS[param],shift=(v:number)=>Math.max(lo*UNIT,Math.min(hi*UNIT,v+value-old.value));
  const next={...curve,points:curve.points.map(p=>p.offset===offset?{...p,value,in_value:shift(p.in_value!),out_value:shift(p.out_value!)}:{...p})};
  if(!validCurve(next,duration,param))throw Error('Image clé hors limites.');
  return next;
 }
 const next:Curve={interpolation:curve?.interpolation??'linear',points:[...(curve?.points??[]).filter(p=>p.offset!==offset).map(p=>({...p})),{offset,value}].sort((a,b)=>a.offset-b.offset)};
 if(!validCurve(next,duration,param))throw Error('Image clé hors limites.');
 return next;
}

const MAX_TIME=6*3600*240000;
// Python round uses ties-to-even. Match its canonical integer boundaries.
function rounded(v:number){const n=Math.floor(v),f=v-n;return f===.5?n+(Math.abs(n)%2):Math.round(v);}
function slope(a:number,b:number,c:number,d:number,t:number){const s=1-t;return 3*(s*s*(b-a)+2*s*t*(c-b)+t*t*(d-c));}
/** Restrict or extend a curve in clip-local ticks, with constant edge values. */
export function sliceCurve(curve:Curve,oldDuration:number,start:number,duration:number,param:Parameter):Curve{
 if(!validCurve(curve,oldDuration,param)||!integer(start,-MAX_TIME,MAX_TIME)||!integer(duration,1,MAX_TIME))throw Error('Découpe de courbe invalide.');
 if(start===0&&duration===oldDuration)return structuredClone(curve);
 const end=start+duration,offsets=[...new Set([start,end,...curve.points.filter(p=>start<p.offset&&p.offset<end).map(p=>p.offset)])].sort((a,b)=>a-b);
 const bezier=curve.interpolation==='bezier'||curve.interpolation==='mixed';
 const points:Point[]=offsets.map(offset=>{const value=rounded(evaluate(curve,offset));return {offset:offset-start,value,...(bezier?{in_value:value,out_value:value}:{}),...(curve.interpolation==='mixed'?{segment:'linear' as const}:{})};});
 if(bezier){
  for(let i=0;i<offsets.length-1;i++){
   const a=offsets[i],b=offsets[i+1];
   for(let j=1;j<curve.points.length;j++){
    const l=curve.points[j-1],r=curve.points[j];
    if(!(l.offset<=a&&a<b&&b<=r.offset))continue;
    const m=mode(curve,l);if(curve.interpolation==='mixed')points[i].segment=m;
    if(m!=='bezier')break;
    const span=r.offset-l.offset,ra=(a-l.offset)/span,rb=(b-l.offset)/span;
    const ta=timeParameter(l,r,ra),tb=timeParameter(l,r,rb),delta=(tb-ta)/3;
    const cv=(t:number)=>cubic(l.value,l.out_value!,r.in_value!,r.value,t);
    const dv=(t:number)=>slope(l.value,l.out_value!,r.in_value!,r.value,t);
    points[i].out_value=rounded(cv(ta)+delta*dv(ta));points[i+1].in_value=rounded(cv(tb)-delta*dv(tb));
    const x1=l.out_time??DEFAULT_HANDLE,x2=r.in_time??DEFAULT_HANDLE;
    if(x1!==DEFAULT_HANDLE||x2!==DEFAULT_HANDLE){
     const outgoing=rounded(delta*slope(0,x1,HANDLE_UNIT-x2,HANDLE_UNIT,ta)/(rb-ra));
     const incoming=rounded(delta*slope(0,x1,HANDLE_UNIT-x2,HANDLE_UNIT,tb)/(rb-ra));
     points[i].out_time=Math.max(0,Math.min(HANDLE_UNIT,outgoing));
     points[i+1].in_time=Math.max(0,Math.min(HANDLE_UNIT-points[i].out_time!,incoming));
    }
    break;
   }
  }
 }else{
  const reduced:Point[]=[];
  for(const p of points){
   reduced.push(p);
   while(reduced.length>=3){
    const [a,b,c]=reduced.slice(-3);
    const same=curve.interpolation==='hold'?a.value===b.value:BigInt(b.value-a.value)*BigInt(c.offset-a.offset)===BigInt(c.value-a.value)*BigInt(b.offset-a.offset);
    if(!same)break;reduced.splice(reduced.length-2,1);
   }
  }
  points.splice(0,points.length,...reduced);
 }
 const result:Curve={interpolation:curve.interpolation,points};
 if(!validCurve(result,duration,param))throw Error('Découpe hors limites de points ou de poignées.');
 return result;
}
