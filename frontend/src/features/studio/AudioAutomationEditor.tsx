import {useMemo,useRef,useState,type PointerEvent} from 'react';
import {Button} from '@/components/ui/button';
import {Diamond,Trash2,ChevronLeft,ChevronRight} from 'lucide-react';
import ClipWaveform from './ClipWaveform';
import type {AudioEnvelope} from './waveform';
import {candidateDocument,effectiveValue,replaceEnvelope,setKeyframe,allowedParameters,type AnimatedDoc} from './automation-document';
import {BOUNDS,UNIT,type Curve,type Parameter} from './automation-curves';
import {graphPosition,graphPath,moveGraphPoint,graphHandles,moveGraphHandle,smoothGraph,type GraphSide} from './automation-graph';
import {convertInterpolation} from './bezier-handles';
import {seconds} from './timeline';
import {effectLabels} from './effects';
import type {Asset,Clip,Doc,Track} from './model';
const W=900,H=200;
type Props={doc:Doc;clip:Clip;track:Track;asset:Asset;assets:Map<string,Asset>;candidate:AnimatedDoc|null;head:number;seek:(n:number)=>void;disabled:boolean;dirty:boolean;setCandidate:(d:AnimatedDoc)=>void;save:()=>void;pause:()=>void;onWaveformPreview?:(envelope:AudioEnvelope|null)=>void};
export default function ClipAutomationEditor({doc,clip,track,asset,assets,candidate,head,seek,disabled,dirty,setCandidate,save,pause,onWaveformPreview}:Props){
 const parameters=allowedParameters(track.type,asset.kind),audio=asset.kind==='audio';
 const [chosen,setParam]=useState<Parameter>(audio?'volume':'x'),[selected,setSelected]=useState<number|null>(null),[error,setError]=useState(''),[preview,setPreview]=useState<Curve|null>(null);
 const param=parameters.includes(chosen)?chosen:parameters[0]??'x';
 const svg=useRef<SVGSVGElement>(null);
 const drag=useRef<{pointer:number;offset:number;curve:Curve;document:AnimatedDoc;side?:GraphSide;clientX:number;clientY:number}|null>(null);
 const current=candidate?.tracks.flatMap(t=>t.clips).find(c=>c.id===clip.id)??clip;
 const curve='automation' in current?(current as import('./automation-document').AnimatedClip).automation?.[param]:undefined;
 const shown=preview??curve,base=effectiveValue(current,param,0),[lo,hi]=BOUNDS[param];
 const envelopes=(current as import('./automation-document').AnimatedClip).automation;
 const effectiveEnvelope=useMemo(()=>({
  volume:param==='volume'?shown:envelopes?.volume,
  gain_db:param==='gain_db'?shown:envelopes?.gain_db,
 }),[param,shown,envelopes]);
 const step=240000*doc.settings.fps_den/doc.settings.fps_num;
 const blocked=disabled||doc.archived||track.locked||track.hidden||!Number.isSafeInteger(step);
 const x=(offset:number)=>offset*W/clip.duration,y=(value:number)=>(hi-value/UNIT)*H/(hi-lo);
 const source=()=>candidate??candidateDocument(doc,assets);
 function edit(fn:()=>AnimatedDoc){if(blocked)return;try{pause();setCandidate(fn());setError('');}catch(e){setError(e instanceof Error?e.message:'Automation invalide.');}}
 function local(e:{clientX:number;clientY:number}){const matrix=svg.current?.getScreenCTM();if(!matrix)throw Error('Graphique indisponible.');return new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());}
 function coordinate(e:{clientX:number;clientY:number}){const p=local(e);return graphPosition(p.x,p.y,W,H,clip.start,clip.duration,step,param);}
 function add(e:{clientX:number;clientY:number}){if(blocked)return;try{const p=coordinate(e);edit(()=>setKeyframe(source(),assets,clip.id,param,clip.start+p.offset,p.value/UNIT));setSelected(p.offset);seek(clip.start+p.offset);}catch(e){setError(e instanceof Error?e.message:'Point invalide.');}}
 function begin(e:PointerEvent<SVGCircleElement>,offset:number,side?:GraphSide){if(blocked||e.button!==0||!curve||drag.current)return;e.stopPropagation();e.preventDefault();e.currentTarget.focus();pause();setSelected(offset);drag.current={pointer:e.pointerId,offset,curve,document:source(),side,clientX:e.clientX,clientY:e.clientY};e.currentTarget.setPointerCapture(e.pointerId);}
 function changed(e:PointerEvent<SVGCircleElement>,d:NonNullable<typeof drag.current>){
  if(d.side){const p=local(e);return moveGraphHandle(d.curve,d.offset,d.side,p.x*clip.duration/W,(hi-p.y/H*(hi-lo))*UNIT,clip.duration,param);}
  return moveGraphPoint(d.curve,d.offset,coordinate(e),clip.duration,param);
 }
 function move(e:PointerEvent<SVGCircleElement>){const d=drag.current;if(!d||d.pointer!==e.pointerId||blocked)return;try{const next=changed(e,d);setPreview(next);if(audio)onWaveformPreview?.({...effectiveEnvelope,[param]:next});setError('');}catch(e){setError(e instanceof Error?e.message:'Déplacement invalide.');}}
 function cancel(){drag.current=null;setPreview(null);onWaveformPreview?.(null);}
 function finish(e:PointerEvent<SVGCircleElement>){const d=drag.current;if(!d||d.pointer!==e.pointerId)return;cancel();if(blocked)return;try{if(Math.hypot(e.clientX-d.clientX,e.clientY-d.clientY)<2){if(!d.side)seek(clip.start+d.offset);return;}const next=changed(e,d);edit(()=>replaceEnvelope(d.document,assets,clip.id,param,next));if(!d.side){const p=coordinate(e);setSelected(p.offset);seek(clip.start+p.offset);}}catch(e){setError(e instanceof Error?e.message:'Déplacement invalide.');}}
 function remove(){if(selected===null||!curve)return;if(curve.interpolation==='bezier'||curve.interpolation==='mixed'){setError('Passe en linéaire avant de supprimer une clé Bézier.');return;}edit(()=>{const points=curve.points.filter(p=>p.offset!==selected);return replaceEnvelope(source(),assets,clip.id,param,points.length?{...curve,points}:null);});setSelected(null);}
 function navigate(direction:number){const points=curve?.points??[],offset=head-clip.start;const p=direction<0?points.filter(p=>p.offset<offset).at(-1):points.find(p=>p.offset>offset&&p.offset<clip.duration);if(p){pause();seek(clip.start+p.offset);setSelected(p.offset);}}
 if(!parameters.length)return null;
 return <section className="hq-automation-editor" aria-label={audio?'Éditeur graphique d’automation audio':'Éditeur graphique d’automation visuelle'}>
  <header className="hq-automation-header"><strong>{audio?'Automation audio':'Automation visuelle'}</strong><span className="truncate text-xs text-muted-foreground" title={asset.filename}>{asset.filename}</span><span className="ml-auto text-xs">{dirty?'Brouillon non enregistré':'Courbe enregistrée ou valeur de base'}</span><Button type="button" size="sm" disabled={blocked||!dirty} onClick={save}>Enregistrer</Button></header>
  <div className="hq-automation-body">
   <div className="hq-automation-tools">
    <span className="text-xs text-muted-foreground">Paramètre</span>
    <div className="flex flex-wrap gap-1">{parameters.map(p=><Button key={p} type="button" size="sm" variant={p===param?'default':'outline'} aria-pressed={p===param} onClick={()=>{cancel();setParam(p);setSelected(null);setError('');}}>{effectLabels[p]}</Button>)}</div>
    <span className="text-xs text-muted-foreground">Interpolation</span>
    {(['linear','hold','bezier'] as const).map(mode=><Button key={mode} type="button" size="sm" variant={curve?.interpolation===mode?'secondary':'outline'} disabled={blocked||!curve} onClick={()=>edit(()=>replaceEnvelope(source(),assets,clip.id,param,convertInterpolation(curve!,mode)))}>{mode==='linear'?'Linéaire':mode==='hold'?'Maintien':'Bézier'}</Button>)}
    <Button type="button" size="sm" variant="outline" disabled={blocked||!curve} onClick={()=>edit(()=>replaceEnvelope(source(),assets,clip.id,param,smoothGraph(curve!)))}>Courbe en S</Button>
    <div className="flex flex-wrap gap-1"><Button type="button" size="icon-sm" variant="outline" aria-label="Clé précédente" onClick={()=>navigate(-1)}><ChevronLeft/></Button><Button type="button" size="icon-sm" variant="outline" aria-label="Ajouter une clé à la tête" disabled={blocked||head<clip.start||head>=clip.start+clip.duration} onClick={()=>edit(()=>setKeyframe(source(),assets,clip.id,param,head,effectiveValue(current,param,head-clip.start)))}><Diamond/></Button><Button type="button" size="icon-sm" variant="outline" aria-label="Clé suivante" onClick={()=>navigate(1)}><ChevronRight/></Button><Button type="button" size="icon-sm" variant="outline" aria-label="Supprimer la clé sélectionnée" disabled={blocked||selected===null} onClick={remove}><Trash2/></Button></div>
   </div>
   <div className="hq-automation-plot">
    <div className="hq-automation-axis">{Array.from({length:5},(_,i)=><span key={i}>{Number((hi-(hi-lo)*i/4).toFixed(2))}{param==='gain_db'?' dB':' %'}</span>)}</div>
    <div className="min-w-0">
     <svg ref={svg} viewBox={'0 0 '+W+' '+H} preserveAspectRatio="none" className="hq-automation-svg" aria-label={audio?"Courbe et forme d’onde audio":"Courbe de transformation visuelle"} onDoubleClick={add} onKeyDown={e=>{if(e.key==='Escape'){e.stopPropagation();cancel();}if(e.key==='Delete'){e.preventDefault();e.stopPropagation();remove();}}}>
      <rect width={W} height={H} fill="var(--background)"/>
      {audio&&<ClipWaveform asset={asset} clip={current} x={0} y={0} width={W} height={H} envelope={effectiveEnvelope}/>}
      {!audio&&<line x1={0} x2={W} y1={y((param==='scale'||param==='opacity'?100:0)*UNIT)} y2={y((param==='scale'||param==='opacity'?100:0)*UNIT)} stroke="var(--muted-foreground)" strokeDasharray="5 4" opacity=".55" pointerEvents="none"/>}
      {Array.from({length:11},(_,i)=><line key={'v'+i} x1={i*W/10} x2={i*W/10} y1={0} y2={H} stroke="var(--border)" pointerEvents="none"/>)}
      {Array.from({length:5},(_,i)=><line key={'h'+i} x1={0} x2={W} y1={i*H/4} y2={i*H/4} stroke="var(--border)" pointerEvents="none"/>)}
      <path d={graphPath(shown,base,clip.duration,param,W,H)} fill="none" stroke="#f87171" strokeWidth="2" vectorEffect="non-scaling-stroke" pointerEvents="none"/>
      {head>=clip.start&&head<clip.start+clip.duration&&<line x1={x(head-clip.start)} x2={x(head-clip.start)} y1={0} y2={H} stroke="#38bdf8" vectorEffect="non-scaling-stroke" pointerEvents="none"/>}
      {curve&&shown&&selected!==null&&graphHandles(curve,selected).map(h=>{
       const anchor=shown.points[curve.points.findIndex(p=>p.offset===selected)];
       const live=graphHandles(shown,anchor.offset).find(v=>v.side===h.side)??h;
       const hx=Math.max(5,Math.min(W-5,x(live.offset))),hy=Math.max(5,Math.min(H-5,y(live.value)));
       return <g key={'handle-'+h.side}>
        <line x1={x(anchor.offset)} y1={y(anchor.value)} x2={hx} y2={hy} stroke="#fbbf24" strokeDasharray="4 2" vectorEffect="non-scaling-stroke" pointerEvents="none"/>
        <circle cx={hx} cy={hy} r="5" fill="#fbbf24" stroke="#1e293b" strokeWidth="1.5" role="button" tabIndex={0} aria-label={h.side==='in'?'Tangente entrante':'Tangente sortante'} className="hq-automation-handle" onDoubleClick={e=>e.stopPropagation()} onPointerDown={e=>begin(e,selected,h.side)} onPointerMove={move} onPointerUp={finish} onPointerCancel={cancel} onLostPointerCapture={cancel} onKeyDown={e=>{
         if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();e.stopPropagation();
         const dx=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,dy=e.key==='ArrowUp'?1:e.key==='ArrowDown'?-1:0;
         edit(()=>replaceEnvelope(source(),assets,clip.id,param,moveGraphHandle(curve,selected,h.side,h.offset+dx*clip.duration*.01,h.value+dy*(hi-lo)*UNIT*.01,clip.duration,param)));
        }}/>
       </g>;
      })}
      {curve?.points.map((p,i)=>{const drawn=shown?.points[i]??p;return <circle key={p.offset} cx={Math.max(5,Math.min(W-5,x(drawn.offset)))} cy={Math.max(5,Math.min(H-5,y(drawn.value)))} r="5" fill={selected===p.offset?'#fff':'#f87171'} stroke="#ef4444" strokeWidth="2" role="button" tabIndex={0} aria-label={'Clé '+seconds(p.offset)+' s, '+p.value/UNIT} className="hq-automation-point" onDoubleClick={e=>e.stopPropagation()} onPointerDown={e=>begin(e,p.offset)} onPointerMove={move} onPointerUp={finish} onPointerCancel={cancel} onLostPointerCapture={cancel} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();setSelected(p.offset);pause();seek(clip.start+p.offset);}}}/>;})}
     </svg>
     <div className="flex justify-between text-xs text-muted-foreground tabular-nums">{Array.from({length:6},(_,i)=><span key={i}>{Number(seconds(clip.start+clip.duration*i/5)).toFixed(2)} s</span>)}</div>
    </div>
   </div>
  </div>
  <p className="text-xs text-muted-foreground">{audio?'Forme d’onde effective (volume × gain × fondus, avant limiteur). ':'Courbe de la propriété sélectionnée. Le moniteur natif utilise la version enregistrée. '}Double-clic : ajouter une clé · Glisser : modifier temps et valeur · Sélectionne une clé Bézier pour afficher ses tangentes jaunes · Suppr : supprimer la clé sélectionnée. Enregistre pour actualiser le rendu natif.</p>
  {error&&<p role="alert" className="text-xs text-destructive">{error}</p>}
 </section>;
}
