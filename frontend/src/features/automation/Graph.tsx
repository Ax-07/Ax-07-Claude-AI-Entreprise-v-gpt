import {useRef,useState,type PointerEvent} from 'react';
import {labels,type Doc,type Node} from './model';
const clamp=(v:number)=>Math.max(-100000,Math.min(100000,Math.round(v)));
const W=200,H=76;
export default function Graph({doc,selected,editable,onSelect,onMove}:{doc:Doc;selected:string;editable:boolean;onSelect:(id:string)=>void;onMove:(id:string,x:number,y:number)=>void}){
  const svg=useRef<SVGSVGElement>(null),drag=useRef<{id:string;start:{x:number;y:number};origin:Node['position'];matrix:DOMMatrix}|null>(null);
  const [preview,setPreview]=useState<{id:string;x:number;y:number}|null>(null);
  const position=(n:Node)=>preview?.id===n.id?preview:n.position;
  const x=Math.min(0,...doc.nodes.map(n=>n.position.x-30)),y=Math.min(0,...doc.nodes.map(n=>n.position.y-30));
  const w=Math.max(700,...doc.nodes.map(n=>n.position.x-x+W+30)),h=Math.max(340,...doc.nodes.map(n=>n.position.y-y+H+30));
  function start(e:PointerEvent<SVGGElement>,n:Node){if(e.button!==0)return;onSelect(n.id);if(!editable)return;const m=svg.current?.getScreenCTM();if(!m)return;const matrix=m.inverse(),p=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix);drag.current={id:n.id,start:p,origin:n.position,matrix};e.currentTarget.setPointerCapture(e.pointerId);}
  function coords(e:PointerEvent<SVGGElement>){const d=drag.current;if(!d)return null;const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(d.matrix);return {id:d.id,x:clamp(d.origin.x+p.x-d.start.x),y:clamp(d.origin.y+p.y-d.start.y)};}
  return <div className="rounded-lg border bg-background overflow-auto"><svg ref={svg} viewBox={x+' '+y+' '+w+' '+h} className="w-full min-w-[640px] min-h-64 max-h-[60vh]" aria-label="Graphe des blocs. Sélection et déplacement au clavier ou à la souris.">
    {doc.edges.map((e,i)=>{const a=doc.nodes.find(n=>n.id===e.from),b=doc.nodes.find(n=>n.id===e.to);if(!a||!b)return null;const p=position(a),q=position(b),sx=p.x+W,sy=p.y+H/2,tx=q.x,ty=q.y+H/2;return <g key={i}><path d={'M '+sx+' '+sy+' C '+(sx+50)+' '+sy+' '+(tx-50)+' '+ty+' '+tx+' '+ty} fill="none" stroke="var(--chart-3)" strokeWidth="2"/><circle cx={tx} cy={ty} r="4" fill="var(--chart-3)"/><text x={(sx+tx)/2} y={(sy+ty)/2-8} fill="var(--muted-foreground)" fontSize="10" textAnchor="middle">{e.output+' → '+e.input}</text></g>;})}
    {doc.nodes.map(n=>{const p=position(n);return <g key={n.id} role="button" tabIndex={0} aria-label={labels[n.type]+' '+n.id} aria-pressed={selected===n.id} className="cursor-pointer focus-visible:outline-2 focus-visible:outline-primary" onClick={()=>onSelect(n.id)} onPointerDown={e=>start(e,n)} onPointerMove={e=>{if(drag.current?.id===n.id)setPreview(coords(e));}} onPointerUp={e=>{const p=coords(e);drag.current=null;setPreview(null);if(p&&editable)onMove(p.id,p.x,p.y);}} onPointerCancel={()=>{drag.current=null;setPreview(null);}} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect(n.id);return;}const delta:Record<string,[number,number]>={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]};if(editable&&delta[e.key]){e.preventDefault();onSelect(n.id);onMove(n.id,clamp(n.position.x+delta[e.key][0]),clamp(n.position.y+delta[e.key][1]));}}}>
      <rect x={p.x} y={p.y} width={W} height={H} rx="10" fill="var(--card)" stroke={selected===n.id?'var(--primary)':'var(--border)'} strokeWidth={selected===n.id?3:1}/>
      <text x={p.x+12} y={p.y+26} fill="var(--foreground)" fontSize="13" fontWeight="600">{labels[n.type]}</text><text x={p.x+12} y={p.y+48} fill="var(--muted-foreground)" fontSize="10">{n.id.length>24?n.id.slice(0,24)+'…':n.id}</text>
      </g>;})}
  </svg></div>;
}
