import {useRef,useState} from 'react';
import {ChevronLeft,ChevronRight,Diamond,RotateCcw} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {candidateDocument,replaceEnvelope,allowedParameters,type AnimatedDoc} from './automation-document';
import {keyframeState,toggleKeyframe,applyKeyframeValues} from './keyframe-controls';
import {BOUNDS,type Parameter} from './automation-curves';
import {convertInterpolation} from './bezier-handles';
import {effectLabels} from './effects';
import {seconds} from './timeline';
import type {Asset,Clip,Doc,Track} from './model';

type Props={doc:Doc;clip:Clip;track:Track;assets:Map<string,Asset>;head:number;seek:(head:number)=>void;disabled:boolean;candidate:AnimatedDoc|null;setCandidate:(doc:AnimatedDoc|null)=>void;dirty:boolean;onKeep:()=>void;saved:boolean;storageError?:string};
function ValueField({value,disabled,param,apply}:{value:number;disabled:boolean;param:Parameter;apply:(value:number)=>void}){
 const [draft,setDraft]=useState(String(Number(value.toFixed(3))));
 const cancelled=useRef(false);
 const [lo,hi]=BOUNDS[param];
 return <Input aria-label={effectLabels[param]+' : valeur candidate'} type="number" min={lo} max={hi} step={.001} value={draft} disabled={disabled}
  className="h-7 min-w-0 px-1 text-right tabular-nums text-xs" onChange={e=>{cancelled.current=false;setDraft(e.target.value);}}
  onBlur={()=>{if(!cancelled.current&&draft.trim()&&Math.round(Number(draft)*1000)!==Math.round(value*1000))apply(Number(draft));cancelled.current=false;setDraft(String(Number(value.toFixed(3))));}}
  onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();e.currentTarget.blur();}if(e.key==='Escape'){e.preventDefault();e.stopPropagation();cancelled.current=true;setDraft(String(Number(value.toFixed(3))));e.currentTarget.blur();}}}/>;
}
export default function AutomationInspector({doc,clip,track,assets,head,seek,disabled,candidate,setCandidate,dirty,onKeep,saved,storageError}:Props){
 const [error,setError]=useState(''),[auto,setAuto]=useState(false);
 const asset=clip.asset_id?assets.get(clip.asset_id):undefined;
 const parameters=asset?allowedParameters(track.type,asset.kind).filter(p=>['x','y','scale','opacity'].includes(p)):[];
 if(!parameters.length)return null;
 const blocked=disabled||track.locked||doc.archived;
 const current=candidate?.tracks.flatMap(t=>t.clips).find(c=>c.id===clip.id)??clip;
 const step=240000*doc.settings.fps_den/doc.settings.fps_num;
 function edit(fn:(d:AnimatedDoc)=>AnimatedDoc){
  if(blocked)return;
  try{setCandidate(fn(candidate??candidateDocument(doc,assets)));setError('');}
  catch(e){setError(e instanceof Error?e.message:'Automation invalide.');}
 }
 return <details className="mt-3 rounded-lg border p-2"><summary className="cursor-pointer text-sm font-medium">Images clés · expérimental</summary>
  <div className="mt-2 grid gap-2">
   <p className="text-xs text-muted-foreground">Automation enregistrable sur disque pour cette révision. Trajectoire indicative : le rendu natif et l’export ne consomment pas encore ces courbes.</p>
   <div className="flex items-center justify-between gap-1"><span className="text-xs tabular-nums">Tête : {seconds(head)} s</span><Button type="button" variant="ghost" size="icon-sm" title="Revenir à la version enregistrée" aria-label="Revenir à la version enregistrée" disabled={!dirty||blocked} onClick={()=>{setCandidate(null);setAuto(false);setError('');}}><RotateCcw/></Button></div>
   {candidate&&<div className="flex flex-wrap items-center gap-1"><span className="text-xs text-muted-foreground">{dirty?'Modifications non enregistrées':saved?'Enregistré sur disque':'Brouillon local'}</span><Button type="button" size="sm" variant="outline" disabled={!dirty||blocked} onClick={onKeep}>Enregistrer</Button></div>}
   <Button type="button" size="sm" variant={auto?'default':'outline'} aria-pressed={auto} disabled={blocked} onClick={()=>setAuto(v=>!v)} className="justify-start"><Diamond fill={auto?'currentColor':'none'}/>Auto Keyframe : {auto?'activé':'désactivé'}</Button>
   <p className="text-xs text-muted-foreground">{auto?'Toute modification numérique crée ou actualise une image clé de la propriété modifiée.':'Ajoute un diamant avant de modifier sa valeur.'}</p>
   {parameters.map(param=>{const s=keyframeState(current,param,head,step);const curve=candidate?.tracks.flatMap(t=>t.clips).find(c=>c.id===clip.id)?.automation?.[param];return <div key={param} className="grid gap-1">
    <div className="flex items-center justify-between text-xs"><span>{effectLabels[param]}</span><span className="text-muted-foreground">{s.count} point{s.count===1?'':'s'}</span></div>
    <div className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-center gap-0.5">
     <ValueField key={head+':'+s.value+':'+s.count} value={s.value} disabled={blocked||!s.active||(!auto&&!s.atKey)} param={param} apply={v=>edit(d=>applyKeyframeValues(d,assets,clip.id,head,{[param]:v},auto))}/>
     <Button type="button" size="icon-sm" variant="ghost" aria-label={effectLabels[param]+' : image clé précédente'} disabled={disabled||s.previous===null} onClick={()=>{if(s.previous!==null)seek(s.previous);}}><ChevronLeft/></Button>
     <Button type="button" size="icon-sm" variant={s.atKey?'default':'ghost'} className={s.atKey?'text-primary-foreground':s.hasCurve?'text-primary':''} aria-label={effectLabels[param]+(s.atKey?' : supprimer l’image clé':' : ajouter une image clé')} aria-pressed={s.atKey} title={s.atKey?'Supprimer l’image clé':'Ajouter une image clé'} disabled={blocked||!s.active} onClick={()=>edit(d=>toggleKeyframe(d,assets,clip.id,param,head))}><Diamond fill={s.atKey?'currentColor':'none'}/></Button>
     <Button type="button" size="icon-sm" variant="ghost" aria-label={effectLabels[param]+' : image clé suivante'} disabled={disabled||s.next===null} onClick={()=>{if(s.next!==null)seek(s.next);}}><ChevronRight/></Button>
    </div>
    {curve&&<div className="flex flex-wrap gap-1"><Button type="button" size="sm" variant={curve.interpolation==='linear'?'secondary':'ghost'} disabled={blocked} onClick={()=>edit(d=>replaceEnvelope(d,assets,clip.id,param,convertInterpolation(curve,'linear')))}>Linéaire</Button><Button type="button" size="sm" variant={curve.interpolation==='hold'?'secondary':'ghost'} disabled={blocked} onClick={()=>edit(d=>replaceEnvelope(d,assets,clip.id,param,convertInterpolation(curve,'hold')))}>Maintien</Button><Button type="button" size="sm" variant={curve.interpolation==='bezier'?'secondary':'ghost'} disabled={blocked} onClick={()=>edit(d=>replaceEnvelope(d,assets,clip.id,param,convertInterpolation(curve,'bezier')))}>Bézier</Button></div>}
   </div>;})}
   <p className="text-xs text-muted-foreground">Tangentes spatiales : X et Y en Bézier, mêmes instants de clés et mêmes poignées temporelles. Place la tête sur une clé commune.</p>
   {storageError&&<p role="alert" className="text-xs text-destructive">{storageError}</p>}
   {error&&<p role="alert" className="text-xs text-destructive">{error}</p>}
  </div>
 </details>;
}
