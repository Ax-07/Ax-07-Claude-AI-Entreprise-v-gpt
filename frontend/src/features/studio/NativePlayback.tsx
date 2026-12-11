import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {Pause,Play,SkipBack,SkipForward,StepBack,StepForward} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {sampleNativeFrame,nativeFrameRGBA,type MonitorSession,type NativeTiming} from '@/api/studio';
import {TICKS} from './model';
import {NativeClock,framePosition} from './native-clock';

export default function NativePlayback({session,head,playing,setHead,setPlaying}:{
 session:MonitorSession;head:number;playing:boolean;setHead:(ticks:number)=>void;setPlaying:(value:boolean)=>void;
}){
 const {width,height,total,fps_num,fps_den}=session.layout!;
 const step=Math.round(TICKS*fps_den/fps_num);
 const position=framePosition(head,step,total);
 const [clock]=useState(()=>new NativeClock(total,fps_num,fps_den));
 const canvas=useRef<HTMLCanvasElement>(null),current=useRef(session),halted=useRef(false);
 const [shown,setShown]=useState<number|null>(null),[error,setError]=useState(''),[stats,setStats]=useState({count:0,skipped:0,fps:0});
 const [timing,setTiming]=useState<{native?:NativeTiming;httpMs:number;paintMs:number}|null>(null);
 const started=useRef(0);
 useLayoutEffect(()=>{
  current.current=session;
  const now=performance.now();
  if(playing&&!clock.playing){started.current=now;setStats({count:0,skipped:0,fps:0});}
  clock.update(position,playing,now);
 },[clock,position,playing,session]);
 useEffect(()=>{
  let disposed=false,raf=0;
  const abort=new AbortController();
  const image=new ImageData(width,height);
  async function pump(){
   if(disposed)return;
   const request=halted.current?null:clock.next(performance.now());
   if(request){
    try{
     const requestStarted=performance.now();
     const frame=await sampleNativeFrame(current.current,request.position,{signal:AbortSignal.any([abort.signal,AbortSignal.timeout(25000)])});
     const received=performance.now();
     if(disposed)return;
     // Une réponse d'avant un seek ou une pause n'est jamais peinte.
     if(clock.accept(request)){
      const ctx=canvas.current?.getContext('2d');
      if(!ctx)throw Error('Canvas natif indisponible.');
      const drawStarted=performance.now();
      nativeFrameRGBA(frame,image.data);
      ctx.putImageData(image,0,0);
      const drawn=performance.now();
      setTiming({native:frame.timing,httpMs:received-requestStarted,paintMs:drawn-drawStarted});
      setShown(request.position);
      if(clock.playing)setStats({count:clock.count,skipped:clock.skipped,fps:clock.count*1000/Math.max(1,drawn-started.current)});
      if(clock.playing)setHead(request.position*step);
      if(clock.ended)setPlaying(false);
     }
    }catch(e){
     if(!disposed){
      halted.current=true;
      clock.invalidate();
      setShown(null);
      canvas.current?.getContext('2d')?.clearRect(0,0,width,height);
      setError(e instanceof Error?e.message:'Décodage non confirmé.');
      setPlaying(false);
     }
    }
   }
   if(!disposed){
    // Pas d'attente d'un raf supplémentaire après un décodage déjà en retard.
    if(!halted.current&&clock.next(performance.now()))void pump();
    else raf=requestAnimationFrame(()=>void pump());
   }
  }
  raf=requestAnimationFrame(()=>void pump());
  return()=>{disposed=true;cancelAnimationFrame(raf);abort.abort();};
 },[clock,step,width,height,setHead,setPlaying]);
 function seek(pos:number){
  setPlaying(false);
  setHead(Math.max(0,Math.min(total-1,pos))*step);
 }
 function toggle(){
  if(halted.current)return;
  if(playing)setPlaying(false);
  else{
   if(position===total-1)setHead(0);
   setPlaying(true);
  }
 }
 useEffect(()=>{
  const pause=()=>setPlaying(false);
  const visibility=()=>{if(document.hidden)pause();};
  function keyboard(e:KeyboardEvent){
   const el=e.target instanceof Element?e.target:null;
   if(e.code!=='Space'||e.repeat||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.defaultPrevented||
      document.querySelector('dialog[open]')||el?.closest('input,textarea,select,button,a,[contenteditable="true"],[role="button"],[role="slider"]'))return;
   e.preventDefault();toggle();
  }
  document.addEventListener('keydown',keyboard);
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('pagehide',pause);
  return()=>{document.removeEventListener('keydown',keyboard);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pagehide',pause);};
 });
 return <div className="grid gap-2">
  <div className="relative min-h-48 bg-black rounded-lg flex items-center justify-center overflow-hidden">
   <canvas ref={canvas} width={width} height={height} className="max-w-full max-h-80 object-contain" aria-label="Moniteur MLT natif"/>
   {shown===null&&!error&&<p role="status" className="absolute text-sm text-white p-3">Décodage de l’image…</p>}
  </div>
  <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Commandes de lecture native">
   <Button type="button" size="icon-sm" variant="outline" aria-label="Première image" title="Première image" onClick={()=>seek(0)}><SkipBack/></Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Image précédente" title="Image précédente" onClick={()=>seek(position-1)}><StepBack/></Button>
   <Button type="button" size="icon" aria-label={playing?'Pause':'Lire'} title={playing?'Pause':'Lire (Espace)'} disabled={!!error} onClick={toggle}>{playing?<Pause/>:<Play/>}</Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Image suivante" title="Image suivante" onClick={()=>seek(position+1)}><StepForward/></Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Dernière image" title="Dernière image" onClick={()=>seek(total-1)}><SkipForward/></Button>
   <Button type="button" size="sm" variant="outline" onClick={()=>seek(Math.floor(total/2))}>Image médiane</Button>
   <span className="text-sm tabular-nums">Image {shown??'—'} / {total-1}</span>
  </div>
  <input type="range" min={0} max={total-1} step={1} value={position} aria-label="Position du moniteur natif" className="w-full accent-primary" onChange={e=>seek(Number(e.target.value))}/>
  {!playing&&shown!==null&&shown!==position&&!error&&<p role="status" className="text-xs text-muted-foreground">Image {shown} affichée en attendant la position {position}.</p>}
  <p className="text-xs text-muted-foreground tabular-nums">{playing?'Lecture muette':'Pause'} · tête : {position} · {fps_num}/{fps_den} i/s · {stats.count} images affichées / {stats.skipped} sautées lors de la dernière lecture · {stats.fps.toFixed(1)} i/s effectives.</p>
  {timing&&<p className="text-xs text-muted-foreground tabular-nums">Dernière image : {timing.native?`MLT ${(timing.native.decodeUs/1000).toFixed(1)} ms · IPC ${(timing.native.ipcUs/1000).toFixed(1)} ms · serveur ${(timing.native.serverUs/1000).toFixed(1)} ms · `:''}requête complète {timing.httpMs.toFixed(1)} ms · canvas {timing.paintMs.toFixed(1)} ms.</p>}
  {error&&<div className="grid gap-2"><p role="alert" className="text-sm text-destructive">{error}</p><Button type="button" variant="outline" onClick={()=>{halted.current=false;clock.invalidate();setError('');}}>Redemander l’image</Button></div>}
 </div>;
}
