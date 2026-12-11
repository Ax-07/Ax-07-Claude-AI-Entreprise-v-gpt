import {useRef,type PointerEvent} from 'react';
import {TICKS,duration,type Doc,type Asset} from './model';
import {clipLabel,snap,seconds,trackLabels} from './timeline';
const HEADER=156,ROW=48,TOP=34;
export default function Timeline({doc,assets,head,zoom,selected,editable,onSeek,onScrubChange,onSelect,onMove}:{doc:Doc;assets:Map<string,Asset>;head:number;zoom:number;selected:string|null;editable:boolean;onSeek:(v:number)=>void;onScrubChange:(value:boolean)=>void;onSelect:(id:string)=>void;onMove:(id:string,trackId:string,start:number)=>void}){
 const svg=useRef<SVGSVGElement>(null),drag=useRef<{id:string;trackId:string;start:number;x:number;y:number}|null>(null);
 const rulerDrag=useRef<{pointer:number;scale:number;horizon:number}|null>(null);
 // Largeur bornée : zoom relatif à la durée du projet, et non millions de pixels.
 const horizon=Math.max(10*TICKS,duration(doc),head),scale=900*zoom/horizon,w=HEADER+900*zoom+30,h=TOP+Math.max(1,doc.tracks.length)*ROW+12;
 function position(e:PointerEvent){const m=svg.current?.getScreenCTM();return m?new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse()):null;}
 return <div className="overflow-auto rounded-lg border"><svg ref={svg} width={w} height={h} viewBox={'0 0 '+w+' '+h} className="max-w-none select-none" aria-label="Timeline multipiste, sélection et déplacement des clips">
 <rect width={w} height={h} fill="var(--background)"/>
 {Array.from({length:11},(_,i)=>{const t=Math.round(horizon*i/10),x=HEADER+t*scale;return <g key={i}><line x1={x} y1={TOP} x2={x} y2={h} stroke="var(--border)"/><text x={x+3} y={21} fontSize="11" fill="var(--muted-foreground)">{seconds(t)} s</text></g>;})}
 <rect x={HEADER} width={w-HEADER} height={TOP} fill="transparent" className="cursor-ew-resize touch-none"
  onPointerDown={e=>{if(e.button!==0||rulerDrag.current)return;const p=position(e);if(!p)return;rulerDrag.current={pointer:e.pointerId,scale,horizon};e.currentTarget.setPointerCapture(e.pointerId);onScrubChange(true);onSeek(snap(doc,Math.max(0,Math.min(horizon,(p.x-HEADER)/scale))));}}
  onPointerMove={e=>{const d=rulerDrag.current,p=position(e);if(d&&d.pointer===e.pointerId&&p)onSeek(snap(doc,Math.max(0,Math.min(d.horizon,(p.x-HEADER)/d.scale))));}}
  onPointerUp={e=>{const d=rulerDrag.current,p=position(e);if(!d||d.pointer!==e.pointerId)return;rulerDrag.current=null;if(p)onSeek(snap(doc,Math.max(0,Math.min(d.horizon,(p.x-HEADER)/d.scale))));onScrubChange(false);if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}}
  onPointerCancel={e=>{if(rulerDrag.current?.pointer===e.pointerId){rulerDrag.current=null;onScrubChange(false);}}}
  onLostPointerCapture={e=>{if(rulerDrag.current?.pointer===e.pointerId){rulerDrag.current=null;onScrubChange(false);}}}/>
 {doc.tracks.map((t,i)=><g key={t.id}><rect x="0" y={TOP+i*ROW} width={w} height={ROW} fill={i%2?'var(--muted)':'var(--card)'} opacity=".55"/><text x="8" y={TOP+i*ROW+19} fill="var(--foreground)" fontSize="12">{t.name.slice(0,19)}</text><text x="8" y={TOP+i*ROW+34} fill="var(--muted-foreground)" fontSize="10">{trackLabels[t.type]}{t.locked?' · verrouillée':''}</text>
 {t.clips.map(c=>{const x=HEADER+c.start*scale,y=TOP+i*ROW+6,cw=Math.max(3,c.duration*scale);return <g key={c.id} tabIndex={0} role="button" aria-label={clipLabel(c,assets)+' à '+seconds(c.start)+' secondes'} aria-pressed={selected===c.id} className="cursor-pointer focus-visible:outline-2 focus-visible:outline-primary" onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect(c.id);}}} onPointerDown={e=>{if(e.button!==0)return;onSelect(c.id);if(!editable||t.locked)return;const p=position(e);if(p){drag.current={id:c.id,trackId:t.id,start:c.start,x:p.x,y:p.y};e.currentTarget.setPointerCapture(e.pointerId);}}} onPointerCancel={()=>{drag.current=null;}} onPointerUp={e=>{const d=drag.current,p=position(e);drag.current=null;if(!editable||!d||d.id!==c.id||!p||Math.hypot(p.x-d.x,p.y-d.y)<4)return;const target=doc.tracks[Math.floor((p.y-TOP)/ROW)];if(target)onMove(c.id,target.id,snap(doc,d.start+(p.x-d.x)/scale));}}>
 <rect x={x} y={y} width={cw} height={ROW-12} rx="3" fill={['audio','music','narration'].includes(t.type)?'#166534':['text','subtitle'].includes(t.type)?'#854d0e':'#4338ca'} stroke={selected===c.id?'#f8fafc':'#818cf8'} strokeWidth={selected===c.id?2:1}/>{cw>25&&<text x={x+5} y={y+22} fontSize="11" fill="#ffffff">{clipLabel(c,assets).slice(0,Math.max(1,Math.floor((cw-10)/7)))}</text>}<title>{clipLabel(c,assets)} · {seconds(c.duration)} s</title></g>;})}</g>)}
 <path d={'M '+(HEADER+head*scale-6)+' 0 H '+(HEADER+head*scale+6)+' V 10 L '+(HEADER+head*scale)+' 16 L '+(HEADER+head*scale-6)+' 10 Z'} fill="#fb7185" pointerEvents="none"/>
 <line x1={HEADER+head*scale} x2={HEADER+head*scale} y1="0" y2={h} stroke="#fb7185" strokeWidth="2" pointerEvents="none"/>
 </svg></div>;
}
