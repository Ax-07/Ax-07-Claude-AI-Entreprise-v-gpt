import {useEffect,useLayoutEffect,useRef,useState,type PointerEvent} from 'react';
import {createPortal} from 'react-dom';
import {geometry,snapAxis,resizeCursor,rotationTransform,scaleTransform,transform,transformedEffects,visuals,visualMediaKey,type Transform,type Visual} from './monitor-transform';
import {previewOpacity} from './effects';
import {streamHref} from './timeline';
import {TICKS,type Asset,type Doc} from './model';
import type {AnimatedClip} from './automation-document';
import AutomationTrajectory from './AutomationTrajectory';
import type {XY} from './trajectory-edit';
import type {Side} from './bezier-handles';

export type TransformControls={doc:Doc;assets:Map<string,Asset>;selected:string|null;animatedClip?:AnimatedClip;onTrajectoryMove?:(offset:number,value:XY,base:AnimatedClip)=>void;onTrajectorySeek?:(head:number)=>void;onTrajectoryHandle?:(offset:number,side:Side,value:XY,base:AnimatedClip)=>void;onSelect:(id:string)=>void;onTransform:(item:Visual,effects:Record<string,number>)=>void};
type Gesture={item:Visual;initial:Transform;value:Transform;pointer:number;sx:number;sy:number;guideX?:number;guideY?:number;mode:'move'|'scale'|'rotate';native?:boolean;cursor:string};
export default function MonitorTransform({controls,head,width:w,height:h,editable,snapEnabled,revision,confirmedRevision,pendingWrite,onLatency,nativePreview,onPreview,onPreviewEnd}:{controls:TransformControls;head:number;width:number;height:number;editable:boolean;snapEnabled:boolean;revision:number;confirmedRevision:number|null;pendingWrite:boolean;onLatency:(ms:number)=>void;nativePreview:boolean;onPreview:(clip:string,value:Transform)=>void;onPreviewEnd:()=>void}){
 const {doc,assets,selected,onSelect,onTransform}=controls;
 const items=visuals(doc,assets,head),item=items.find(v=>v.clip.id===selected);
 const svg=useRef<SVGSVGElement>(null),preview=useRef<HTMLCanvasElement>(null),gesture=useRef<Gesture|null>(null);
 const [draft,setDraft]=useState<Gesture|null>(null),[loaded,setLoaded]=useState(false);
 const [rotationPointer,setRotationPointer]=useState<{x:number;y:number}|null>(null);
 const nodes=useRef(new Map<string,HTMLImageElement|HTMLVideoElement>());
 const mediaKey=visualMediaKey(items,head);
 const sourceItems=useRef(items);sourceItems.current=items;
 const sourceHead=useRef(head);sourceHead.current=head;
 const [held,setHeld]=useState<{gesture:Gesture;revision:number;head:number;released:number;busySeen:boolean}|null>(null);
 const heldRef=useRef(held);heldRef.current=held;
 const display=draft??held?.gesture??null;
 useEffect(()=>{
  let alive=true;setLoaded(false);
  const local=new Map<string,HTMLImageElement|HTMLVideoElement>();nodes.current=local;
  const ready=()=>{if(alive)setLoaded([...local.values()].every(el=>el instanceof HTMLImageElement?el.complete&&el.naturalWidth>0:el.readyState>=2&&!el.seeking));};
  for(const i of sourceItems.current){
   const el=i.asset.kind==='image'?new Image():document.createElement('video');local.set(i.clip.id,el);
   if(el instanceof HTMLVideoElement){
    el.muted=true;el.preload='auto';el.playsInline=true;
    el.onloadedmetadata=()=>{el.currentTime=Math.max(0,Math.min(Math.max(0,el.duration-.001),(i.clip.source_in+sourceHead.current-i.clip.start)/TICKS));};
    el.onseeked=ready;el.onloadeddata=ready;
   }else el.onload=ready;
   el.onerror=()=>{if(alive)setLoaded(false);};
   el.src=streamHref(i.asset.id);
  }
  ready();
  return()=>{alive=false;for(const el of local.values()){el.onerror=null;if(el instanceof HTMLVideoElement){el.onloadedmetadata=null;el.onseeked=null;el.onloadeddata=null;el.pause();el.removeAttribute('src');el.load();}else{el.onload=null;el.removeAttribute('src');}}};
 },[mediaKey]);
 const endPreviewRef=useRef(onPreviewEnd);endPreviewRef.current=onPreviewEnd;
 function cancel(){const active=gesture.current;gesture.current=null;setDraft(null);setRotationPointer(null);if(active?.native)endPreviewRef.current();if(active&&svg.current?.hasPointerCapture(active.pointer))svg.current.releasePointerCapture(active.pointer);}
 useLayoutEffect(()=>{if(!draft)return;const root=document.documentElement;root.setAttribute("data-studio-transform-cursor",draft.cursor);return()=>root.removeAttribute("data-studio-transform-cursor");},[draft?.cursor]);
 useEffect(()=>()=>endPreviewRef.current(),[]);
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&gesture.current){e.preventDefault();e.stopImmediatePropagation();cancel();}};document.addEventListener('keydown',key,true);window.addEventListener('blur',cancel);return()=>{document.removeEventListener('keydown',key,true);window.removeEventListener('blur',cancel);};},[]);
 useEffect(()=>{cancel();},[head,revision,editable]);
 useLayoutEffect(()=>{
  if(!held)return;
  if(head!==held.head){setHeld(null);return;}
  if(revision>held.revision&&confirmedRevision===revision){onLatency(performance.now()-held.released);setHeld(null);return;}
  if(pendingWrite&&!held.busySeen){setHeld({...held,busySeen:true});return;}
  if(!pendingWrite&&held.busySeen&&revision===held.revision){setHeld(null);}
 },[held,head,revision,confirmedRevision,pendingWrite,onLatency]);
 useEffect(()=>{if(!held)return;const timeout=window.setTimeout(()=>setHeld(null),15000);return()=>window.clearTimeout(timeout);},[held]);
 useLayoutEffect(()=>{
  if(!display||display.native||!loaded)return;
  const ctx=preview.current?.getContext('2d');if(!ctx)return;
  ctx.fillStyle='black';ctx.fillRect(0,0,w,h);
  for(const i of items){
   const el=nodes.current.get(i.clip.id);if(!el)continue;
   const t=i.clip.id===display.item.clip.id?display.value:transform(i.clip),g=geometry(w,h,i.asset,t);
   // Les vidéos neutres occupent le cadre opaque ; les images gardent leur alpha.
   if(i.asset.kind==='video'&&!Object.keys(i.clip.effects??{}).some(k=>['x','y','scale','rotation','opacity','video_in','video_out'].includes(k))&&i.clip.id!==display.item.clip.id){ctx.fillStyle='black';ctx.fillRect(0,0,w,h);}
   ctx.save();ctx.globalAlpha=previewOpacity(i.clip,head);ctx.translate(g.cx,g.cy);ctx.rotate(t.rotation*Math.PI/180);ctx.drawImage(el,-g.dw/2,-g.dh/2,g.dw,g.dh);ctx.restore();
  }
 },[display,loaded,head,doc,assets,w,h]);
 function point(e:PointerEvent){const r=svg.current!.getBoundingClientRect();return {x:(e.clientX-r.left)*w/r.width,y:(e.clientY-r.top)*h/r.height};}
 function begin(e:PointerEvent,item:Visual,mode:Gesture['mode'],cursor:string){
  if(!editable||heldRef.current||e.button!==0||gesture.current)return;e.preventDefault();e.stopPropagation();onSelect(item.clip.id);
  if(item.track.locked)return;
  if(mode==='rotate')setRotationPointer({x:e.clientX,y:e.clientY});
  else setRotationPointer(null);
  const {x,y}=point(e),initial=transform(item.clip);
  const g={item,initial,value:initial,pointer:e.pointerId,sx:x,sy:y,mode,cursor,native:nativePreview};gesture.current=g;setDraft(g);svg.current!.setPointerCapture(e.pointerId);
 }
 function move(e:PointerEvent){const g=gesture.current;if(!g||g.pointer!==e.pointerId)return;if(g.mode==='rotate')setRotationPointer({x:e.clientX,y:e.clientY});const {x,y}=point(e),b=geometry(w,h,g.item.asset,g.initial);
  let value=g.initial,guideX=-1,guideY=-1;
  if(g.mode==='move'){
   const rect=svg.current!.getBoundingClientRect(),bypass=!snapEnabled||e.shiftKey;
   const sx=snapAxis(g.initial.x+(x-g.sx)*100/w,b.width,w,rect.width,bypass);
   const sy=snapAxis(g.initial.y+(y-g.sy)*100/h,b.height,h,rect.height,bypass);
   value={...g.initial,x:sx.value,y:sy.value};guideX=sx.guide;guideY=sy.guide;
   if(Math.hypot((x-g.sx)*rect.width/w,(y-g.sy)*rect.height/h)<1){value=g.initial;guideX=guideY=-1;}
  }else value=g.mode==='scale'?scaleTransform(g.initial,b.cx,b.cy,g.sx,g.sy,x,y):rotationTransform(g.initial,b.cx,b.cy,g.sx,g.sy,x,y,e.shiftKey);
  gesture.current={...g,value,guideX,guideY};setDraft(gesture.current);
  if(g.native&&(g.value.x!==value.x||g.value.y!==value.y||g.value.scale!==value.scale||g.value.rotation!==value.rotation))onPreview(g.item.clip.id,value);
 }
 function end(e:PointerEvent){const g=gesture.current;if(!g||g.pointer!==e.pointerId)return;move(e);const final=gesture.current!;cancel();if(svg.current?.hasPointerCapture(e.pointerId))svg.current.releasePointerCapture(e.pointerId);
  if(Object.keys(final.initial).some(k=>final.initial[k as keyof Transform]!==final.value[k as keyof Transform])){
   setHeld({gesture:{...final,guideX:-1,guideY:-1},revision,head,released:performance.now(),busySeen:false});
   onTransform(final.item,transformedEffects(final.item.clip,final.value));
  }
 }
 const chosen=display?.item??item,t=display?.value??(chosen?transform(chosen.clip):null),b=chosen&&t?geometry(w,h,chosen.asset,t):null;
 const handle=Math.max(w,h)/90;
 return <>
  {display&&!display.native&&loaded&&<canvas ref={preview} width={w} height={h} className="hq-native-transform-preview" aria-label="Aperçu local de transformation"/>}
  <svg ref={svg} viewBox={`0 0 ${w} ${h}`} className="hq-native-transform-overlay" style={{pointerEvents:editable&&!held?undefined:"none"}} aria-label="Transformation des clips" data-montage-gesture={draft?'active':undefined} onPointerMove={move} onPointerUp={end} onPointerCancel={cancel} onLostPointerCapture={cancel}>
   {items.map(i=>{const v=transform(i.clip),g=geometry(w,h,i.asset,v);return <rect key={i.clip.id} transform={`rotate(${v.rotation} ${g.cx} ${g.cy})`} x={g.cx-g.dw/2} y={g.cy-g.dh/2} width={g.dw} height={g.dh} fill="transparent" pointerEvents={editable&&!held?"all":"none"} className={i.track.locked?'cursor-not-allowed':'cursor-move'} onPointerDown={e=>begin(e,i,'move','move')}/>;})}

   {chosen&&b&&t&&<g transform={`rotate(${t.rotation} ${b.cx} ${b.cy})`}>
    <rect x={b.cx-b.dw/2} y={b.cy-b.dh/2} width={b.dw} height={b.dh} stroke="#fff" fill="none" strokeWidth="2" vectorEffect="non-scaling-stroke" pointerEvents="none"/>
    {!chosen.track.locked&&(editable||held)&&<>
     {[-1,0,1].flatMap(x=>[-1,0,1].filter(y=>x!==0||y!==0).map(y=><rect key={x+':'+y} x={b.cx+x*b.dw/2-handle/2} y={b.cy+y*b.dh/2-handle/2} width={handle} height={handle} fill="white" stroke="#111" vectorEffect="non-scaling-stroke" style={{cursor:resizeCursor(x,y,t.rotation)}} onPointerDown={e=>begin(e,chosen,'scale',resizeCursor(x,y,t.rotation))}/>))}
     <line x1={b.cx} y1={b.cy-b.dh/2} x2={b.cx} y2={b.cy-b.dh/2-handle*2} stroke="white" vectorEffect="non-scaling-stroke" pointerEvents="none"/>
     <circle cx={b.cx} cy={b.cy-b.dh/2-handle*2} r={handle*.65} fill="white" stroke="#111" className="hq-studio-rotate-cursor" onPointerEnter={e=>{if(editable&&!held&&!gesture.current&&e.pointerType!=='touch')setRotationPointer({x:e.clientX,y:e.clientY});}} onPointerMove={e=>{if(editable&&!held&&!gesture.current&&e.pointerType!=='touch')setRotationPointer({x:e.clientX,y:e.clientY});}} onPointerLeave={()=>{if(gesture.current?.mode!=='rotate')setRotationPointer(null);}} onPointerDown={e=>begin(e,chosen,'rotate','rotate')}/>
    </>}
   </g>}
   {item&&controls.animatedClip?.id===item.clip.id&&!draft&&!held&&<AutomationTrajectory key={item.clip.id+':'+revision} clip={controls.animatedClip} head={head} width={w} height={h} editable={editable&&!item.track.locked} onMove={controls.onTrajectoryMove} onSeek={controls.onTrajectorySeek} onHandle={controls.onTrajectoryHandle}/>}
   {draft&&draft.guideX!==undefined&&draft.guideX>=0&&<line x1={Math.max(1,Math.min(w-1,draft.guideX*w/2))} x2={Math.max(1,Math.min(w-1,draft.guideX*w/2))} y1={0} y2={h} stroke="#59e5ca" strokeWidth="2" strokeDasharray="6 3" vectorEffect="non-scaling-stroke" pointerEvents="none" className="hq-native-snap-guide"/>}
   {draft&&draft.guideY!==undefined&&draft.guideY>=0&&<line y1={Math.max(1,Math.min(h-1,draft.guideY*h/2))} y2={Math.max(1,Math.min(h-1,draft.guideY*h/2))} x1={0} x2={w} stroke="#59e5ca" strokeWidth="2" strokeDasharray="6 3" vectorEffect="non-scaling-stroke" pointerEvents="none" className="hq-native-snap-guide"/>}
  </svg>
  {item&&controls.animatedClip?.id===item.clip.id&&(controls.animatedClip.automation?.x||controls.animatedClip.automation?.y)&&!draft&&!held&&<span className="absolute top-1 left-1 bg-black/80 text-white text-xs px-1 pointer-events-none">Trajectoire candidate · image non animée</span>}
  {rotationPointer&&editable&&!held&&createPortal(<svg aria-hidden="true" className="hq-studio-rotation-pointer" style={{left:rotationPointer.x,top:rotationPointer.y}} viewBox="0 0 32 32"><path d="M25 13 A10 10 0 1 0 23 24 M25 5 V14 H16" fill="none" stroke="#111" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round"/><path d="M25 13 A10 10 0 1 0 23 24 M25 5 V14 H16" fill="none" stroke="white" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/></svg>,document.body)}
  {draft&&<span className="absolute z-30 bottom-1 left-1 bg-black/80 text-white text-xs px-1 pointer-events-none">{draft.value.x} / {draft.value.y} % · {draft.value.scale} % · {draft.value.rotation}°{draft.native?' · aperçu MLT':!loaded?' · cadre seul (média non prêt)':' · aperçu local'}</span>}
 </>;
}
