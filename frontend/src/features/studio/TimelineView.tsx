import {memo,useEffect,useLayoutEffect,useMemo,useRef,useState,type PointerEvent,type DragEvent} from 'react';
import {TICKS,duration,type Doc,type Asset,type Clip,type Track} from './model';
import {clipLabel,snap,seconds,trackLabels,type Edit} from './timeline';
import {gesturePreview,type GestureMode,type GesturePreview} from './clip-gesture';
import {groupPreview,selectClips,type GroupPreview} from './group-gesture';
import {MEDIA_DRAG_TYPE,mediaDropPreview,matchesMediaDrag,type MediaDrag,type DropPreview} from './media-drop';
import ClipWaveform from './ClipWaveform';
import ClipThumbnails from './ClipThumbnails';
import type {AudioEnvelopes} from './waveform';
import {trackCode,rulerTicks,rulerLabel} from './timeline-appearance';
const HEADER=184,ROW=58,TOP=32;
const EMPTY_ENVELOPE={};
type TrackField='locked'|'muted'|'hidden';
type Drag={pointer:number;ids:string[];clip:Clip;track:Track;mode:GestureMode;x:number;y:number;scale:number;head:number;magnet:boolean;node:SVGGElement;doc:Doc};
export default function Timeline({doc,assets,head,zoom,selected,editable,magnet,onSeek,onScrubChange,onSelect,onEditStart,onEdit,mediaDrag,projectId,revision,onMediaDrop,onTrackToggle,envelopes}:{envelopes?:AudioEnvelopes;doc:Doc;assets:Map<string,Asset>;head:number;zoom:number;selected:string[];editable:boolean;magnet:boolean;onSeek:(v:number)=>void;onScrubChange:(value:boolean)=>void;onSelect:(ids:string[])=>void;onEditStart:()=>void;onEdit:(op:Extract<Edit,{kind:'update'|'move-group'}>,label:string)=>void;mediaDrag:MediaDrag|null;projectId:string;revision:number;onMediaDrop:(assetId:string,trackId:string,start:number)=>void;onTrackToggle:(id:string,field:TrackField)=>void}){
 const svg=useRef<SVGSVGElement>(null),drag=useRef<Drag|null>(null);
 const [drop,setDrop]=useState<DropPreview|null>(null);
 useEffect(()=>{if(!mediaDrag||!editable)setDrop(null);},[mediaDrag,editable]);
 const [preview,setPreview]=useState<GesturePreview|GroupPreview|null>(null),[notice,setNotice]=useState(''),[dragging,setDragging]=useState(false);
 function cancel(){
  const d=drag.current;drag.current=null;setPreview(null);setDragging(false);
  if(d?.node.hasPointerCapture(d.pointer))d.node.releasePointerCapture(d.pointer);
 }
 useEffect(()=>{
  if(!editable)cancel();
 },[editable]);
 useEffect(()=>{
  const blur=()=>cancel();
  const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&drag.current){e.preventDefault();cancel();}};
  window.addEventListener('blur',blur);window.addEventListener('keydown',key);
  return()=>{window.removeEventListener('blur',blur);window.removeEventListener('keydown',key);};
 },[]);
 const rulerDrag=useRef<{pointer:number;scale:number;horizon:number}|null>(null);
 // Largeur bornée : zoom relatif à la durée du projet, et non millions de pixels.
 const horizon=Math.max(10*TICKS,duration(doc),head),scale=900*zoom/horizon,w=HEADER+900*zoom+30,h=TOP+Math.max(1,doc.tracks.length)*ROW+12;
 function position(e:{clientX:number;clientY:number}){const m=svg.current?.getScreenCTM();return m?new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse()):null;}
 function dropCandidate(e:DragEvent<SVGSVGElement>){
  if(!editable||!mediaDrag||mediaDrag.projectId!==projectId||mediaDrag.revision!==revision||!e.dataTransfer.types.includes(MEDIA_DRAG_TYPE)||drag.current||rulerDrag.current)return null;
  const p=position(e);if(!p||p.x<HEADER||p.x>w||p.y<TOP)return null;
  const track=doc.tracks[Math.floor((p.y-TOP)/ROW)];if(!track)return null;
  return mediaDropPreview(doc,assets,mediaDrag.assetId,track,(p.x-HEADER)/scale,scale,head,magnet&&!e.altKey);
 }
 function over(e:DragEvent<SVGSVGElement>){
  const next=dropCandidate(e);setDrop(next);
  if(!next)return;
  e.preventDefault();e.dataTransfer.dropEffect=next.error?'none':'copy';
 }
 function insert(e:DragEvent<SVGSVGElement>){
  const next=dropCandidate(e);setDrop(null);
  if(!next)return;
  e.preventDefault();
  if(!matchesMediaDrag(e.dataTransfer.getData(MEDIA_DRAG_TYPE),mediaDrag,projectId,revision))return;
  if(next.error){setNotice(next.error);return;}
  onMediaDrop(next.assetId,next.trackId,next.start);
 }
 function begin(e:PointerEvent<SVGGElement>,track:Track,clip:Clip){
  if(e.button!==0||drag.current||rulerDrag.current)return;
  e.currentTarget.focus({preventScroll:true});
  const extend=e.ctrlKey||e.metaKey||e.shiftKey;
  const ids=selectClips(selected,clip.id,extend);
  onSelect(ids);setNotice('');
  if(extend||!editable||track.locked)return;
  const p=position(e);if(!p)return;
  const attr=e.target instanceof Element?e.target.getAttribute('data-trim'):null;
  const mode:GestureMode=ids.length>1?'move':attr==='left'||attr==='right'?attr:'move';
  onEditStart();
  drag.current={pointer:e.pointerId,ids,clip,track,mode,x:p.x,y:p.y,scale,head,magnet,node:e.currentTarget,doc};
  e.currentTarget.setPointerCapture(e.pointerId);setDragging(true);
 }
 function candidate(e:PointerEvent<SVGGElement>,d:Drag){
  const p=position(e);if(!p||d.doc!==doc)return null;
  if(Math.hypot(p.x-d.x,p.y-d.y)<3)return null;
  if(d.ids.length>1)return groupPreview(doc,assets,d.ids,(p.x-d.x)/d.scale,d.scale,d.head,d.magnet&&!e.altKey);
  const target=d.mode==='move'?doc.tracks[Math.floor((p.y-TOP)/ROW)]:d.track;
  if(!target)return null;
  return gesturePreview(doc,assets,d.clip,d.track,target,d.mode,(p.x-d.x)/d.scale,d.scale,d.head,d.magnet&&!e.altKey);
 }
 function move(e:PointerEvent<SVGGElement>){
  const d=drag.current;if(!d||d.pointer!==e.pointerId)return;
  if(!editable||d.doc!==doc){cancel();return;}
  setPreview(candidate(e,d));
 }
 function finish(e:PointerEvent<SVGGElement>){
  const d=drag.current;if(!d||d.pointer!==e.pointerId)return;
  const next=editable?candidate(e,d):null;
  cancel();
  if(!next||!next.changed)return;
  if(next.error){setNotice(next.error);return;}
  onEdit(next.op,next.op.kind==='move-group'?'Déplacer '+next.op.ids.length+' clips':d.mode==='move'?'Déplacer le clip':d.mode==='left'?'Ajuster le début du clip':'Ajuster la fin du clip');
 }
 const ghosts=preview?('items' in preview?preview.items.map(({clip,trackId,start})=>({id:clip.id,trackId,start,duration:clip.duration})):[preview.op]):[];
 const ghostIds=useMemo(()=>new Set(preview?('items' in preview?preview.items.map(({clip})=>clip.id):[preview.op.id]):[]),[preview]);
 const ticks=useMemo(()=>rulerTicks(horizon,scale),[horizon,scale]);
 const majorTicks=useMemo(()=>ticks.filter(t=>t.major),[ticks]);
 const handlers:TrackEvents={
  clear:e=>{if(e.button===0&&!drag.current&&!rulerDrag.current){svg.current?.focus({preventScroll:true});onSelect([]);}},
  toggle:onTrackToggle,select:onSelect,begin,move,finish,
  cancel:e=>{if(drag.current?.pointer===e.pointerId)cancel();}
 };
 const latestHandlers=useRef(handlers);
 useLayoutEffect(()=>{latestHandlers.current=handlers;});
 // Stable identity for rendering; event handlers always read the latest committed state.
 const events=useMemo<TrackEvents>(()=>({
  clear:e=>latestHandlers.current.clear(e),toggle:(id,field)=>latestHandlers.current.toggle(id,field),
  select:ids=>latestHandlers.current.select(ids),begin:(e,t,c)=>latestHandlers.current.begin(e,t,c),
  move:e=>latestHandlers.current.move(e),finish:e=>latestHandlers.current.finish(e),
  cancel:e=>latestHandlers.current.cancel(e)
 }),[]);
 return <div className="grid gap-1"><div className="hq-timeline-scroll overflow-auto rounded-sm border"><svg ref={svg} tabIndex={0} onDragOver={over} onDrop={insert} onDragLeave={e=>{if(!(e.relatedTarget instanceof Node)||!e.currentTarget.contains(e.relatedTarget))setDrop(null);}} data-clip-gesture={dragging?'active':undefined} width={w} height={h} viewBox={'0 0 '+w+' '+h} className="hq-timeline-svg max-w-none select-none" aria-label="Timeline multipiste, sélection et déplacement des clips">
 <rect width={w} height={h} fill="var(--background)"/>
 <rect width={w} height={TOP} fill="var(--muted)"/>
 <text x="10" y="20" fontSize="11" fill="var(--muted-foreground)" fontWeight="600">PISTES · {doc.tracks.length}</text>
 {ticks.map(({tick,major})=>{const x=HEADER+tick*scale;return <g key={tick} pointerEvents="none"><line x1={x} y1={major?15:24} x2={x} y2={TOP} stroke="var(--muted-foreground)" opacity={major ? .8 : .45}/>{major&&<text x={x+4} y={12} fontSize="10" fill="var(--foreground)">{rulerLabel(tick)}</text>}</g>;})}
 <rect x={HEADER} width={w-HEADER} height={TOP} fill="transparent" className="cursor-ew-resize touch-none"
  onPointerDown={e=>{if(e.button!==0||rulerDrag.current||drag.current)return;const p=position(e);if(!p)return;svg.current?.focus({preventScroll:true});rulerDrag.current={pointer:e.pointerId,scale,horizon};e.currentTarget.setPointerCapture(e.pointerId);onScrubChange(true);onSeek(snap(doc,Math.max(0,Math.min(horizon,(p.x-HEADER)/scale))));}}
  onPointerMove={e=>{const d=rulerDrag.current,p=position(e);if(d&&d.pointer===e.pointerId&&p)onSeek(snap(doc,Math.max(0,Math.min(d.horizon,(p.x-HEADER)/d.scale))));}}
  onPointerUp={e=>{const d=rulerDrag.current,p=position(e);if(!d||d.pointer!==e.pointerId)return;rulerDrag.current=null;if(p)onSeek(snap(doc,Math.max(0,Math.min(d.horizon,(p.x-HEADER)/d.scale))));onScrubChange(false);if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}}
  onPointerCancel={e=>{if(rulerDrag.current?.pointer===e.pointerId){rulerDrag.current=null;onScrubChange(false);}}}
  onLostPointerCapture={e=>{if(rulerDrag.current?.pointer===e.pointerId){rulerDrag.current=null;onScrubChange(false);}}}/>
 <TrackLayer doc={doc} assets={assets} scale={scale} w={w} majorTicks={majorTicks} selected={selected} editable={editable} ghostIds={ghostIds} envelopes={envelopes} events={events}/>
 {preview&&<g pointerEvents="none">
  {ghosts.map(c=><rect key={c.id} x={HEADER+c.start*scale} y={TOP+doc.tracks.findIndex(t=>t.id===c.trackId)*ROW+6} width={Math.max(3,c.duration*scale)} height={ROW-12} rx="3" fill={preview.error?'#991b1b':'#6366f1'} fillOpacity=".8" stroke={preview.error?'#fca5a5':'#e0e7ff'} strokeWidth="2" strokeDasharray="4 2"/>)} 
  {preview.guide!==null&&<line x1={HEADER+preview.guide*scale} x2={HEADER+preview.guide*scale} y1="0" y2={h} stroke="#fbbf24" strokeWidth="2" strokeDasharray="4 3"/>}
 </g>}
 {drop&&<g pointerEvents="none">
  <rect x={HEADER+drop.start*scale} y={TOP+doc.tracks.findIndex(t=>t.id===drop.trackId)*ROW+6} width={Math.max(3,drop.duration*scale)} height={ROW-12} rx="3" fill={drop.error?'#991b1b':'#6366f1'} fillOpacity=".8" stroke={drop.error?'#fca5a5':'#e0e7ff'} strokeWidth="2" strokeDasharray="4 2"/>
  {drop.guide!==null&&<line x1={HEADER+drop.guide*scale} x2={HEADER+drop.guide*scale} y1="0" y2={h} stroke="#fbbf24" strokeWidth="2" strokeDasharray="4 3"/>}
 </g>}
 <path d={'M '+(HEADER+head*scale-6)+' 0 H '+(HEADER+head*scale+6)+' V 10 L '+(HEADER+head*scale)+' 16 L '+(HEADER+head*scale-6)+' 10 Z'} fill="#38bdf8" pointerEvents="none"/>
 <line x1={HEADER+head*scale} x2={HEADER+head*scale} y1="0" y2={h} stroke="#38bdf8" strokeWidth="2" pointerEvents="none"/>
 </svg></div>
 <p className="min-h-5 text-xs text-muted-foreground" role="status">{drop?(drop.error||('Insérer '+(assets.get(drop.assetId)?.filename??'média')+' · '+seconds(drop.start)+' s · durée '+seconds(drop.duration)+' s'+(drop.guide!==null?' · magnétisme':''))):preview?(preview.error||(preview.op.kind==='move-group'?preview.op.ids.length+' clips · déplacement '+seconds(preview.op.delta)+' s':'Début '+seconds(preview.op.start)+' s · entrée source '+seconds(preview.op.source_in)+' s · durée '+seconds(preview.op.duration)+' s')+(preview.guide!==null?' · magnétisme':'')):notice||'Ctrl+clic ou Maj+clic : sélection multiple. Glisse le groupe horizontalement. Alt : désactiver temporairement le magnétisme.'}</p></div>;
}

type TrackEvents={
 clear:(e:PointerEvent<SVGRectElement>)=>void;
 toggle:(id:string,field:TrackField)=>void;
 select:(ids:string[])=>void;
 begin:(e:PointerEvent<SVGGElement>,track:Track,clip:Clip)=>void;
 move:(e:PointerEvent<SVGGElement>)=>void;
 finish:(e:PointerEvent<SVGGElement>)=>void;
 cancel:(e:PointerEvent<SVGGElement>)=>void;
};
type TrackLayerProps={doc:Doc;assets:Map<string,Asset>;scale:number;w:number;
 majorTicks:ReturnType<typeof rulerTicks>;selected:string[];editable:boolean;
 ghostIds:Set<string>;envelopes?:AudioEnvelopes;events:TrackEvents};
// The playhead is deliberately not a prop: only geometry, selection or media changes
// invalidate this subtree. Query subscriptions inside individual media remain live.
const TrackLayer=memo(function TrackLayer({doc,assets,scale,w,majorTicks,selected,editable,ghostIds,envelopes,events}:TrackLayerProps){
 return <> {doc.tracks.map((t,i)=><g key={t.id}><rect x="0" y={TOP+i*ROW} width={w} height={ROW} onPointerDown={events.clear} fill={i%2?'var(--muted)':'var(--card)'}/>
 <line x1="0" x2={w} y1={TOP+(i+1)*ROW} y2={TOP+(i+1)*ROW} stroke="var(--border)"/>
 {majorTicks.map(({tick})=><line key={tick} x1={HEADER+tick*scale} x2={HEADER+tick*scale} y1={TOP+i*ROW} y2={TOP+(i+1)*ROW} stroke="var(--border)" pointerEvents="none"/>)}
 <rect x="0" y={TOP+i*ROW} width={HEADER-1} height={ROW-1} fill="var(--card)"/>
 <rect x="7" y={TOP+i*ROW+7} width="30" height="19" rx="3" fill="var(--primary)"/>
 <text x="22" y={TOP+i*ROW+20} textAnchor="middle" fill="var(--primary-foreground)" fontSize="10" fontWeight="600">{trackCode(t.type)}{doc.tracks.slice(0,i+1).filter(a=>a.type===t.type).length}</text>
 <text x="43" y={TOP+i*ROW+20} fill="var(--foreground)" fontSize="11" fontWeight="500">{t.name.slice(0,20)}</text>
 <text x="8" y={TOP+i*ROW+44} fill="var(--muted-foreground)" fontSize="10">{trackLabels[t.type].slice(0,10)}</text>
 {([{field:'locked',label:t.locked?'Déverrouiller':'Verrouiller',text:'V'},{field:'muted',label:t.muted?'Réactiver le son':'Couper le son',text:'M'},{field:'hidden',label:t.hidden?'Afficher':'Masquer',text:'H'}] as const).map(({field,label,text},j)=><g key={field} role="button" tabIndex={editable?0:-1} aria-disabled={!editable} aria-pressed={t[field]} aria-label={label+' '+t.name} className="hq-timeline-track-control" onPointerDown={e=>e.stopPropagation()} onClick={()=>{if(editable)events.toggle(t.id,field);}} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();if(editable)events.toggle(t.id,field);}}}>
 <rect x={100+j*26} y={TOP+i*ROW+31} width="23" height="21" rx="3" fill={t[field]?'var(--primary)':'var(--muted)'} stroke="var(--border)"/>
 <text x={111.5+j*26} y={TOP+i*ROW+45} textAnchor="middle" fontSize="10" fill={t[field]?'var(--primary-foreground)':'var(--foreground)'} pointerEvents="none">{text}</text><title>{label}</title></g>)}
 <line x1={HEADER-1} x2={HEADER-1} y1={TOP+i*ROW} y2={TOP+(i+1)*ROW} stroke="var(--border)"/>
 {t.clips.map(c=>{
  const x=HEADER+c.start*scale,y=TOP+i*ROW+6,cw=Math.max(3,c.duration*scale);
  const handle=Math.min(8,cw/3);
  const asset=c.asset_id?assets.get(c.asset_id):undefined;
  const audio=['audio','music','narration'].includes(t.type),caption=['text','subtitle'].includes(t.type);
  const color=audio?'#145e52':caption?'#73531f':'#244e79',stripe=audio?'#58b9a2':caption?'#e1b45e':'#64a4e1';
  const showHandles=editable&&!t.locked&&cw>=12&&!(selected.length>1&&selected.includes(c.id));
  return <g key={c.id} tabIndex={0} role="button" aria-label={clipLabel(c,assets)+' à '+seconds(c.start)+' secondes'} aria-pressed={selected.includes(c.id)} className="cursor-pointer touch-none focus-visible:outline-2 focus-visible:outline-primary"
   onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();events.select(selectClips(selected,c.id,e.ctrlKey||e.metaKey||e.shiftKey));}}}
   onPointerDown={e=>events.begin(e,t,c)} onPointerMove={events.move} onPointerUp={events.finish}
   onPointerCancel={events.cancel}
   onLostPointerCapture={events.cancel}>
   <rect x={x} y={y} width={cw} height={ROW-12} rx="3" fill={color} stroke={selected.includes(c.id)?'#f8fafc':stripe} strokeWidth={selected.includes(c.id)?2:1} opacity={ghostIds.has(c.id) ? .45 : t.hidden ? .35 : 1}/>
   <rect x={x+1} y={y+1} width={Math.max(1,cw-2)} height="17" rx="2" fill={stripe} opacity=".22" pointerEvents="none"/>
   {cw>12&&<line x1={x+2} x2={x+cw-2} y1={y+19} y2={y+19} stroke={stripe} opacity=".5" pointerEvents="none"/>}
   {cw>25&&<text x={x+Math.min(11,handle+4)} y={y+13} fontSize="10" fill="#ffffff" pointerEvents="none">{clipLabel(c,assets).slice(0,Math.max(1,Math.floor((cw-20)/7)))}</text>}
   {asset?.kind==='audio'&&cw>=20&&<ClipWaveform asset={asset} clip={c} x={x+2} y={y+21} width={cw-4} height={ROW-35} envelope={envelopes?.[c.id]??EMPTY_ENVELOPE} compact/>}
   {asset&&asset.kind!=='audio'&&cw>=32&&!t.hidden&&!ghostIds.has(c.id)&&<ClipThumbnails asset={asset} clip={c} x={x+2} y={y+21} width={cw-4} height={ROW-35}/>}
   {showHandles&&<><rect data-trim="left" x={x} y={y} width={handle} height={ROW-12} rx="2" fill={stripe} opacity={selected.includes(c.id) ? .8 : .35} className="cursor-ew-resize"><title>Ajuster le début</title></rect><rect data-trim="right" x={x+cw-handle} y={y} width={handle} height={ROW-12} rx="2" fill={stripe} opacity={selected.includes(c.id) ? .8 : .35} className="cursor-ew-resize"><title>Ajuster la fin</title></rect></>}
   <title>{clipLabel(c,assets)} · {seconds(c.duration)} s</title>
  </g>;
 })}</g>)}

 </>;
});
