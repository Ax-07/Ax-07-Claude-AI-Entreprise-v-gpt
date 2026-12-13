import {useEffect,useRef,useState,type PointerEvent} from 'react';
import {trajectory} from './automation-trajectory';
import {effectiveValue,type AnimatedClip} from './automation-document';
import {moveTrajectoryClip,trajectoryDelta,type XY} from './trajectory-edit';
type Drag={pointer:number;offset:number;initial:XY;sx:number;sy:number;scaleX:number;scaleY:number;target:SVGRectElement;base:AnimatedClip};
export default function AutomationTrajectory({clip,head,width,height,editable,onMove,onSeek}:{clip:AnimatedClip;head:number;width:number;height:number;editable:boolean;onMove?:(offset:number,value:XY,base:AnimatedClip)=>void;onSeek?:(head:number)=>void}){
 const ref=useRef<Drag|null>(null),[draft,setDraft]=useState<AnimatedClip|null>(null),[error,setError]=useState('');
 const t=trajectory(draft??clip,head,width,height),r=Math.max(width,height)*.007;
 function cancel(){const d=ref.current;ref.current=null;setDraft(null);if(d?.target.hasPointerCapture(d.pointer))d.target.releasePointerCapture(d.pointer);}
 useEffect(()=>{cancel();setError('');},[clip,head,width,height,editable]);
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&ref.current){e.preventDefault();e.stopImmediatePropagation();cancel();}};window.addEventListener('keydown',key,true);return()=>window.removeEventListener('keydown',key,true);},[]);
 function begin(e:PointerEvent<SVGRectElement>,offset:number){
  if(!editable||!onMove||e.button!==0||ref.current||offset>=clip.duration)return;
  const matrix=e.currentTarget.ownerSVGElement?.getScreenCTM();if(!matrix||!matrix.a||!matrix.d)return;
  e.stopPropagation();e.preventDefault();setError('');
  ref.current={pointer:e.pointerId,offset,initial:{x:effectiveValue(clip,'x',offset),y:effectiveValue(clip,'y',offset)},sx:e.clientX,sy:e.clientY,scaleX:matrix.a,scaleY:matrix.d,target:e.currentTarget,base:clip};
  e.currentTarget.setPointerCapture(e.pointerId);
 }
 function value(e:PointerEvent<SVGRectElement>,d:Drag){return trajectoryDelta(d.initial,(e.clientX-d.sx)/d.scaleX,(e.clientY-d.sy)/d.scaleY,width,height);}
 function move(e:PointerEvent<SVGRectElement>){const d=ref.current;if(!d||d.pointer!==e.pointerId)return;e.stopPropagation();try{setDraft(moveTrajectoryClip(d.base,d.offset,value(e,d)));setError('');}catch(err){setError(err instanceof Error?err.message:'Déplacement invalide.');}}
 function end(e:PointerEvent<SVGRectElement>){const d=ref.current;if(!d||d.pointer!==e.pointerId)return;e.stopPropagation();const v=value(e,d);cancel();try{if(Math.hypot(e.clientX-d.sx,e.clientY-d.sy)>=2){moveTrajectoryClip(d.base,d.offset,v);onMove?.(d.offset,v,d.base);}else onSeek?.(clip.start+d.offset);}catch(err){setError(err instanceof Error?err.message:'Déplacement invalide.');}}
 if(!t)return null;
 return <g pointerEvents="none" aria-label="Trajectoire candidate X/Y" data-automation-trajectory="visible" data-montage-gesture={draft?'active':undefined}>
  {t.segments.map((s,i)=>{const d=s.map((p,j)=>(j?'L':'M')+p.x+' '+p.y).join(' ');return <g key={i}><path d={d} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><path d={d} fill="none" stroke="#59e5ca" strokeWidth="1.5" strokeDasharray="5 3" vectorEffect="non-scaling-stroke"/></g>;})}
  {t.keys.map(p=><g key={p.offset}><rect x={p.x-r} y={p.y-r} width={2*r} height={2*r} transform={`rotate(45 ${p.x} ${p.y})`} fill={p.keyX&&p.keyY?'#59e5ca':'#fff'} stroke="#111" vectorEffect="non-scaling-stroke"/><rect x={p.x-r*2} y={p.y-r*2} width={4*r} height={4*r} fill="transparent" pointerEvents={editable&&p.offset<clip.duration?'all':'none'} className="cursor-move touch-none" onPointerDown={e=>begin(e,p.offset)} onPointerMove={move} onPointerUp={end} onPointerCancel={e=>{e.stopPropagation();cancel();}} onLostPointerCapture={e=>{e.stopPropagation();cancel();}}><title>Image clé · cliquer pour rejoindre, glisser pour déplacer</title></rect></g>)}
  {t.current&&<g><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#59e5ca" strokeWidth="2" vectorEffect="non-scaling-stroke"/><path d={`M${t.current.x-r*2.4} ${t.current.y}h${r*4.8}M${t.current.x} ${t.current.y-r*2.4}v${r*4.8}`} stroke="#59e5ca" vectorEffect="non-scaling-stroke"/></g>}
  {error&&<text x={width/2} y={height-12} textAnchor="middle" fill="#ffb4a9" stroke="#111" strokeWidth=".3" fontSize={Math.max(10,width/65)}>{error}</text>}
 </g>;
}
