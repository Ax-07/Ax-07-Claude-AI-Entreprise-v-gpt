import {useEffect,useRef,useState} from 'react';
import {Button} from '@/components/ui/button';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {duration,type Doc,type Asset} from './model';
import {monitorSize} from './preview-model';
import {MontagePreview} from './preview-engine';
import {transportShortcut} from './montage-shortcuts';
export default function ProgramMonitor({doc,assets,head,playing,setHead,setPlaying,disabled}:{doc:Doc;assets:Map<string,Asset>;head:number;playing:boolean;setHead:(t:number)=>void;setPlaying:(b:boolean)=>void;disabled:boolean}){
 const [open,setOpen]=useState(false),[status,setStatus]=useState(''),[captions,setCaptions]=useState('');
 const canvas=useRef<HTMLCanvasElement>(null),engine=useRef<MontagePreview|null>(null),position=useRef(head);position.current=head;
 const size=monitorSize(doc.settings.width,doc.settings.height);
 useEffect(()=>{
  if(!open||disabled||!canvas.current)return;
  setCaptions('');setStatus('');
  const p=new MontagePreview(canvas.current,doc,assets,setHead,setPlaying,setStatus,setCaptions);engine.current=p;p.seek(position.current);
  const pause=()=>setPlaying(false);
  const visibility=()=>{if(document.hidden)pause();};
  document.addEventListener('visibilitychange',visibility);window.addEventListener('pagehide',pause);
  return()=>{document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pagehide',pause);p.destroy();engine.current=null;};
 },[open,disabled,doc,assets,setHead,setPlaying]);
 useEffect(()=>{if(!playing)engine.current?.seek(head);},[head,playing,open,disabled,doc,assets]);
 useEffect(()=>{engine.current?.setPlaying(playing);},[playing,open,disabled,doc,assets]);
 useEffect(()=>{
  function keyboard(e:KeyboardEvent){
   const el=e.target instanceof Element?e.target:null;
   const interactive=!!el?.closest('input,textarea,select,button,a,summary,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"],[role="spinbutton"],[role="slider"],[role="tab"]');
   const action=transportShortcut(e,interactive||!!document.querySelector('dialog[open],[role="dialog"][aria-modal="true"],[data-clip-gesture="active"],[data-montage-gesture="active"]'));
   if(!action||e.repeat||!open||disabled||!duration(doc)||(!el||el!==document.body&&el!==document.documentElement&&!el.closest('#main'))||action==='toggle'&&el.closest('[role="button"]'))return;
   e.preventDefault();setPlaying(action==='toggle'?!playing:action==='play');
  }
  document.addEventListener('keydown',keyboard);
  return()=>document.removeEventListener('keydown',keyboard);
 },[open,disabled,doc,playing,setPlaying]);
 return <Card><CardHeader><CardTitle>Moniteur montage</CardTitle><CardDescription>Aperçu synchronisé local, approximatif : priorité à la dernière piste visuelle, six pistes audio au maximum, gain limité au niveau du navigateur.</CardDescription></CardHeader><CardContent className="grid gap-2">
 <div className="relative min-h-48 bg-black rounded-lg flex items-center justify-center overflow-hidden">{open&&!disabled?<><canvas ref={canvas} width={size.width} height={size.height} className="max-w-full max-h-80 object-contain" aria-label="Prévisualisation du montage"/>{captions&&<div className="absolute inset-x-2 bottom-2 text-center whitespace-pre-wrap break-words text-white bg-black/70 text-sm p-1">{captions}</div>}</>:<p className="text-sm text-white p-3">{disabled?'Aperçu interrompu pendant la modification.':'Aucun média chargé avant ouverture.'}</p>}</div>
 <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={disabled} onClick={()=>{setPlaying(false);setOpen(!open);}}>{open?'Fermer l’aperçu':'Ouvrir l’aperçu'}</Button><Button type="button" disabled={!open||disabled||duration(doc)===0} onClick={()=>setPlaying(!playing)}>{playing?'Pause':'Lire'}</Button></div>
 {open&&!disabled&&status&&<p role="status" className="text-xs text-muted-foreground">{status}</p>}<p className="text-xs text-muted-foreground">Pas un rendu FFmpeg : les superpositions, codecs, fondus et sous-titres peuvent différer de l’export.</p>
 </CardContent></Card>;
}
