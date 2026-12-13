import {trajectory} from './automation-trajectory';
import type {AnimatedClip} from './automation-document';
export default function AutomationTrajectory({clip,head,width,height}:{clip:AnimatedClip;head:number;width:number;height:number}){
 const t=trajectory(clip,head,width,height);if(!t)return null;
 const r=Math.max(width,height)*.007;
 return <g pointerEvents="none" aria-label="Trajectoire candidate X/Y" data-automation-trajectory="visible">
  {t.segments.map((s,i)=>{const d=s.map((p,j)=>(j?'L':'M')+p.x+' '+p.y).join(' ');return <g key={i}><path d={d} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><path d={d} fill="none" stroke="#59e5ca" strokeWidth="1.5" strokeDasharray="5 3" vectorEffect="non-scaling-stroke"/></g>;})}
  {t.keys.map(p=><g key={p.offset}><rect x={p.x-r} y={p.y-r} width={2*r} height={2*r} transform={`rotate(45 ${p.x} ${p.y})`} fill={p.keyX&&p.keyY?'#59e5ca':'#fff'} stroke="#111" vectorEffect="non-scaling-stroke"/></g>)}
  {t.current&&<g><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#111" strokeWidth="4" vectorEffect="non-scaling-stroke"/><circle cx={t.current.x} cy={t.current.y} r={r*1.6} fill="none" stroke="#59e5ca" strokeWidth="2" vectorEffect="non-scaling-stroke"/><path d={`M${t.current.x-r*2.4} ${t.current.y}h${r*4.8}M${t.current.x} ${t.current.y-r*2.4}v${r*4.8}`} stroke="#59e5ca" vectorEffect="non-scaling-stroke"/></g>}
 </g>;
}
