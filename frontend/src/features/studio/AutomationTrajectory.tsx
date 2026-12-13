import {useEffect,useRef,useState,type PointerEvent} from 'react';
import {trajectory} from './automation-trajectory';
import {effectiveValue,type AnimatedClip} from './automation-document';
import {moveTrajectoryClip,trajectoryDelta,type XY} from './trajectory-edit';
import {spatialHandles,moveSpatialHandle,type Side} from './bezier-handles';
type Drag={pointer:number;offset:number;initial:XY;sx:number;sy:number;scaleX:number;scaleY:number;target:SVGRectElement;base:AnimatedClip;side?:Side};
export default function AutomationTrajectory({clip,head,width,height,editable,onMove,onSeek,onHandle}:{clip:AnimatedClip;head:number;width:number;height:number;editable:boolean;onMove?:(offset:number,value:XY,base:AnimatedClip)=>void;onSeek?:(head:number)=>void;onHandle?:(offset:number,side:Side,value:XY,base:AnimatedClip)=>void}){
 const ref=useRef<Drag|null>(null),[draft,setDraft]=useState<AnimatedClip|null>(null),[error,setError]=useState('');
 const t=trajectory(draft??clip,head,width,height),r=Math.max(width,height)*.007;
 function cancel(){const d=ref.current;ref.current=null;setDraft(null);if(d?.target.hasPointerCapture(d.pointer))d.target.releasePointerCapture(d.pointer);}
 useEffect(()=>{cancel();setError('');},[clip,head,width,height,editable]);
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&ref.current){e.preventDefault();e.stopImmediatePropagation();cancel();}};window.addEventListener('keydown',key,true);return()=>window.removeEventListener('keydown',key,true);},[]);
 function begin(e:PointerEvent<SVGRectElement>,offset:number,side?:Side){
  if(!editable||!(side?onHandle:onMove)||e.button!==0||ref.current||offset>=clip.duration)return;
  const matrix=e.currentTarget.ownerSVGElement?.getScreenCTM();if(!matrix||!matrix.a||!matrix.d)return;
  e.stopPropagation();e.preventDefault();setError('');
  const handle=side?spatialHandles(clip,offset).find(h=>h.side===side):null;
  if(side&&!handle)return;
  ref.current={pointer:e.pointerId,offset,side,initial:handle?{x:handle.x,y:handle.y}:{x:effectiveValue(clip,'x',offset),y:effectiveValue(clip,'y',offset)},sx:e.clientX,sy:e.clientY,scaleX:matrix.a,scaleY:matrix.d,target:e.currentTarget,base:clip};
  e.currentTarget.setPointerCapture(e.pointerId);
 }
 function value(e:PointerEvent<SVGRectElement>,d:Drag){return trajectoryDelta(d.initial,(e.clientX-d.sx)/d.scaleX,(e.clientY-d.sy)/d.scaleY,width,height);}
 function move(e:PointerEvent<SVGRectElement>){const d=ref.current;if(!d||d.pointer!==e.pointerId)return;e.stopPropagation();try{const v=value(e,d);setDraft(d.side?moveSpatialHandle(d.base,d.offset,d.side,v.x,v.y):moveTrajectoryClip(d.base,d.offset,v));setError('');}catch(err){setError(err instanceof Error?err.message:'Déplacement invalide.');}}
 function end(e:PointerEvent<SVGRectElement>){const d=ref.current;if(!d||d.pointer!==e.pointerId)return;e.stopPropagation();const v=value(e,d);cancel();try{if(Math.hypot(e.clientX-d.sx,e.clientY-d.sy)>=2){if(d.side){moveSpatialHandle(d.base,d.offset,d.side,v.x,v.y);onHandle?.(d.offset,d.side,v,d.base);}else{moveTrajectoryClip(d.base,d.offset,v);onMove?.(d.offset,v,d.base);}}else if(!d.side)onSeek?.(clip.start+d.offset);}catch(err){setError(err instanceof Error?err.message:'Déplacement invalide.');}}
 if(!t)return null;
 return <g pointerEvents="none" aria-label="Trajectoire candidate X/Y" data-automation-trajectory="visible" data-montage-gesture={draft?'active':undefined}>
  {t.segments.map((s,i)=>{const d=s.map((p,j)=>(j?'L':'M')+p.x+' '+p.y).join(' ');return <g key={i}><path d={d} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><path d={d} fill="none" stroke="#59e5ca" strokeWidth="1.5" strokeDasharray="5 3" vectorEffect="non-scaling-stroke"/></g>;})}
  {t.keys.map(p=><g key={p.offset}><rect x={p.x-r} y={p.y-r} width={2*r} height={2*r} transform={`rotate(45 ${p.x} ${p.y})`} fill={p.keyX&&p.keyY?'#59e5ca':'#fff'} stroke="#111" vectorEffect="non-scaling-stroke"/><rect x={p.x-r*2} y={p.y-r*2} width={4*r} height={4*r} fill="transparent" pointerEvents={editable&&p.offset<clip.duration?'all':'none'} className="cursor-move touch-none" onPointerDown={e=>begin(e,p.offset)} onPointerMove={move} onPointerUp={end} onPointerCancel={e=>{e.stopPropagation();cancel();}} onLostPointerCapture={e=>{e.stopPropagation();cancel();}}><title>Image clé · cliquer pour rejoindre, glisser pour déplacer</title></rect></g>)}
  {spatialHandles(draft??clip,head-clip.start).map(h=>{
   const x=width*(.5+h.x/100),y=height*(.5+h.y/100),ax=width*(.5+h.anchorX/100),ay=height*(.5+h.anchorY/100);
   // Offset coincident default handles visually; drag delta is applied to the real control value.
   const coincident=Math.hypot(x-ax,y-ay)<r*2,px=coincident?ax+(h.side==='in'?-1:1)*r*4:x,py=y;
   return <g key={h.side}><line x1={ax} y1={ay} x2={px} y2={py} stroke="#fbbf24" strokeDasharray={coincident?'2 3':undefined} vectorEffect="non-scaling-stroke"/><circle cx={px} cy={py} r={r*1.1} fill="#fbbf24" stroke="#111" vectorEffect="non-scaling-stroke"/><rect x={px-r*2} y={py-r*2} width={4*r} height={4*r} fill="transparent" pointerEvents={editable&&onHandle?'all':'none'} className="cursor-move touch-none" onPointerDown={e=>begin(e,h.offset,h.side)} onPointerMove={move} onPointerUp={end} onPointerCancel={e=>{e.stopPropagation();cancel();}} onLostPointerCapture={e=>{e.stopPropagation();cancel();}}><title>{h.side==='in'?'Tangente entrante':'Tangente sortante'}</title></rect></g>;
  })}
  {t.current&&<g><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#59e5ca" strokeWidth="2" vectorEffect="non-scaling-stroke"/><path d={`M${t.current.x-r*2.4} ${t.current.y}h${r*4.8}M${t.current.x} ${t.current.y-r*2.4}v${r*4.8}`} stroke="#59e5ca" vectorEffect="non-scaling-stroke"/></g>}
  {error&&<text x={width/2} y={height-12} textAnchor="middle" fill="#ffb4a9" stroke="#111" strokeWidth=".3" fontSize={Math.max(10,width/65)}>{error}</text>}
 </g>;
}
