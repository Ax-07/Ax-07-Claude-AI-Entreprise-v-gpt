import {useRef,useState,type ReactNode,type PointerEvent,type KeyboardEvent} from 'react';
import {GripVertical,GripHorizontal,RotateCcw} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {defaultLayout,resizeDelta,resizeLayout,sideSizes,heightSizes,type Handle,type WorkspaceLayout} from './workspace-layout';

const labels={left:'Largeur de la médiathèque',right:'Largeur de l’inspecteur',height:'Hauteur des panneaux'};
export default function StudioWorkspace({media,monitor,inspector,timeline}:{media:ReactNode;monitor:ReactNode;inspector:ReactNode;timeline:ReactNode}){
 const [layout,setLayout]=useState<WorkspaceLayout>(defaultLayout);
 const root=useRef<HTMLDivElement>(null);
 const drag=useRef<{handle:Handle;pointer:number;start:number;width:number;layout:WorkspaceLayout}|null>(null);
 function begin(e:PointerEvent<HTMLDivElement>,handle:Handle){
  if(e.button!==0||drag.current||!root.current)return;
  e.preventDefault();e.currentTarget.focus({preventScroll:true});
  drag.current={handle,pointer:e.pointerId,start:handle==='height'?e.clientY:e.clientX,width:root.current.clientWidth,layout};
  e.currentTarget.setPointerCapture(e.pointerId);
 }
 function move(e:PointerEvent<HTMLDivElement>){
  const d=drag.current;if(!d||d.pointer!==e.pointerId)return;
  setLayout(resizeDelta(d.layout,d.handle,(d.handle==='height'?e.clientY:e.clientX)-d.start,d.width));
 }
 function end(e:PointerEvent<HTMLDivElement>){
  if(drag.current?.pointer!==e.pointerId)return;
  drag.current=null;
  if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
 }
 function keyboard(e:KeyboardEvent<HTMLDivElement>,handle:Handle){
  const sizes=handle==='height'?heightSizes:sideSizes;
  const direction=handle==='height'?(e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0):(e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0)*(handle==='right'?-1:1);
  if(!direction&&e.key!=='Home'&&e.key!=='End')return;
  e.preventDefault();e.stopPropagation();
  setLayout(l=>resizeLayout(l,handle,e.key==='Home'?sizes[0]:e.key==='End'?sizes[sizes.length-1]:l[handle]+direction*(handle==='height'?40:4)));
 }
 function handle(kind:Handle){
  const vertical=kind!=='height',sizes=vertical?sideSizes:heightSizes;
  return <div role="separator" aria-orientation={vertical?'vertical':'horizontal'} aria-label={labels[kind]} aria-valuemin={sizes[0]} aria-valuemax={sizes[sizes.length-1]} aria-valuenow={layout[kind]} aria-valuetext={layout[kind]+(vertical?' %':' px')} aria-controls={kind==='left'?'studio-media':kind==='right'?'studio-inspector':'studio-upper'} tabIndex={0} title={labels[kind]+' · glisser ou utiliser les flèches'} className={'hq-studio-handle hq-studio-handle-'+kind}
   onPointerDown={e=>begin(e,kind)} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end} onKeyDown={e=>keyboard(e,kind)}>
   {vertical?<GripVertical className="size-4" aria-hidden="true"/>:<GripHorizontal className="size-4" aria-hidden="true"/>}
  </div>;
 }
 return <div ref={root} className="hq-studio-workspace min-w-0" data-left={layout.left} data-right={layout.right} data-height={layout.height}>
  <div className="flex items-center justify-between gap-2 pb-2"><span className="text-xs text-muted-foreground">Espace de montage</span><Button type="button" variant="ghost" size="sm" onClick={()=>setLayout(defaultLayout)}><RotateCcw className="size-4"/>Réinitialiser les panneaux</Button></div>
  <div className="hq-studio-upper" id="studio-upper">
   <section id="studio-media" aria-label="Médiathèque" className="hq-studio-pane">{media}</section>
   {handle('left')}
   <section aria-label="Moniteur" className="hq-studio-pane">{monitor}</section>
   {handle('right')}
   <section id="studio-inspector" aria-label="Inspecteur" className="hq-studio-pane">{inspector}</section>
  </div>
  {handle('height')}
  <section aria-label="Timeline" className="min-w-0">{timeline}</section>
 </div>;
}
