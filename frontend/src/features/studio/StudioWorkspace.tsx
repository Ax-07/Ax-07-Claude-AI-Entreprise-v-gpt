import {useRef,useState,type ReactNode,type PointerEvent,type KeyboardEvent} from 'react';
import {GripVertical,GripHorizontal,RotateCcw,PanelLeft,PanelRight,Clapperboard,Maximize2,Minimize2,AudioLines,Image,Upload,Palette} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {defaultLayout,resizeDelta,resizeLayout,sizesFor,type Handle,type WorkspaceLayout} from './workspace-layout';

import {modePreset,type StudioMode} from './workspace-modes';
const labels={left:'Largeur de la médiathèque',right:'Largeur de l’inspecteur',height:'Hauteur des panneaux'};
export default function StudioWorkspace({media,monitor,inspector,timeline,delivery,mode,onMode,modeDisabled}:{media:ReactNode;monitor:ReactNode;inspector:ReactNode;timeline:ReactNode;delivery:ReactNode;mode:StudioMode;onMode:(mode:StudioMode)=>void;modeDisabled:boolean}){
 const [layout,setLayout]=useState<WorkspaceLayout>(defaultLayout);
 const [mediaVisible,setMediaVisible]=useState(true),[inspectorVisible,setInspectorVisible]=useState(true);
 const [expanded,setExpanded]=useState(false);
 const root=useRef<HTMLDivElement>(null);
 function reset(){setLayout(defaultLayout);setMediaVisible(true);setInspectorVisible(true);setExpanded(false);}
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
  const sizes=sizesFor(handle);
  const direction=handle==='height'?(e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0):(e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0)*(handle==='right'?-1:1);
  if(!direction&&e.key!=='Home'&&e.key!=='End')return;
  e.preventDefault();e.stopPropagation();
  setLayout(l=>resizeLayout(l,handle,e.key==='Home'?sizes[0]:e.key==='End'?sizes[sizes.length-1]:l[handle]+direction*(handle==='height'?40:handle==='left'?2:4)));
 }
 function handle(kind:Handle){
  const vertical=kind!=='height',sizes=sizesFor(kind);
  return <div role="separator" aria-orientation={vertical?'vertical':'horizontal'} aria-label={labels[kind]} aria-valuemin={sizes[0]} aria-valuemax={sizes[sizes.length-1]} aria-valuenow={layout[kind]} aria-valuetext={layout[kind]+(vertical?' %':' px')} aria-controls={kind==='left'?'studio-media':kind==='right'?'studio-inspector':'studio-upper'} tabIndex={0} title={labels[kind]+' · glisser ou utiliser les flèches'} className={'hq-studio-handle hq-studio-handle-'+kind}
   onPointerDown={e=>begin(e,kind)} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end} onKeyDown={e=>keyboard(e,kind)}>
   {vertical?<GripVertical className="size-4" aria-hidden="true"/>:<GripHorizontal className="size-4" aria-hidden="true"/>}
  </div>;
 }
 return <div ref={root} className="hq-studio-workspace min-w-0" data-left={layout.left} data-right={layout.right} data-height={layout.height} data-media-visible={mediaVisible} data-inspector-visible={inspectorVisible} data-timeline-expanded={expanded}>
  <nav className="hq-studio-modes" aria-label="Espaces de travail Studio">
   {([{id:'edit',label:'Édition',Icon:Clapperboard},{id:'audio',label:'Audio',Icon:AudioLines},{id:'graphics',label:'Graphismes',Icon:Image},{id:'delivery',label:'Livraison',Icon:Upload}] as const).map(({id,label,Icon})=><Button key={id} type="button" size="sm" variant={mode===id?'default':'ghost'} aria-pressed={mode===id} disabled={modeDisabled} onClick={()=>{if(mode===id)return;const preset=modePreset(id);setLayout({left:preset.left,right:preset.right,height:preset.height});setMediaVisible(true);setInspectorVisible(true);setExpanded(false);onMode(id);}}><Icon/>{label}</Button>)}
   <Button type="button" size="sm" variant="ghost" disabled title="Étalonnage non disponible"><Palette/>Étalonnage · à venir</Button>
  </nav>
  <div className="hq-studio-mode-content" hidden={mode==='delivery'}>
  <div className="hq-studio-workbar" role="group" aria-label="Disposition du Studio">
   <span className="hq-studio-workspace-title"><Clapperboard className="size-4" aria-hidden="true"/>{mode==='audio'?'Mixage et automation':mode==='graphics'?'Composition et transformations':'Montage multipiste'}</span>
   <div className="flex flex-wrap items-center gap-1">
    <Button type="button" size="sm" variant={mediaVisible?'secondary':'ghost'} aria-pressed={mediaVisible} aria-controls="studio-media" onClick={()=>{setExpanded(false);setMediaVisible(v=>!v);}}><PanelLeft/>Médias</Button>
    <Button type="button" size="sm" variant={inspectorVisible?'secondary':'ghost'} aria-pressed={inspectorVisible} aria-controls="studio-inspector" onClick={()=>{setExpanded(false);setInspectorVisible(v=>!v);}}><PanelRight/>Inspecteur</Button>
    <Button type="button" size="sm" variant={expanded?'secondary':'ghost'} aria-pressed={expanded} aria-controls="studio-upper studio-timeline" onClick={()=>setExpanded(v=>!v)}>{expanded?<Minimize2/>:<Maximize2/>}{expanded?'Restaurer la vue':'Agrandir la timeline'}</Button>
    <Button type="button" variant="ghost" size="icon-sm" title="Réinitialiser les panneaux" aria-label="Réinitialiser les panneaux" onClick={reset}><RotateCcw/></Button>
   </div>
  </div>
  <div className="hq-studio-upper" id="studio-upper" hidden={expanded}>
   <section id="studio-media" aria-label="Médiathèque" className="hq-studio-pane" hidden={!mediaVisible}>{media}</section>
   {mediaVisible&&handle('left')}
   <section aria-label="Moniteur" className="hq-studio-pane hq-studio-monitor-pane">{monitor}</section>
   {inspectorVisible&&handle('right')}
   <section id="studio-inspector" aria-label="Inspecteur" className="hq-studio-pane" hidden={!inspectorVisible}>{inspector}</section>
  </div>
  {!expanded&&handle('height')}
  <section id="studio-timeline" aria-label="Timeline" className="min-w-0">{timeline}</section>
  </div>
  <section hidden={mode!=='delivery'} aria-label="Livraison">{delivery}</section>
 </div>;
}
