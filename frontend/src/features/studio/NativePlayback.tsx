import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import {Pause,Play,SkipBack,SkipForward,StepBack,StepForward,Volume2,VolumeX} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {sampleNativeFrame,previewNativeFrame,nativeFrameRGBA,getNativePCM,type MonitorSession,type NativeTiming} from '@/api/studio';
import {TICKS} from './model';
import MonitorTransform,{type TransformControls} from './MonitorTransform';
import {GestureQueue} from './gesture-queue';
import type {Transform} from './monitor-transform';
import {NativeClock,framePosition} from './native-clock';
import {NativeAudio} from './native-audio';
import {transportShortcut} from './montage-shortcuts';
import {PlaybackMeasurement,ScrubMeasurement,type PlaybackReport} from './playback-measurement';
import {runScrubProbe,type ProbeState,type ScrubProbeReport} from './scrub-probe';

export default function NativePlayback({session,suspended=false,projectRevision,pendingWrite,head,playing,setHead,setPlaying,scrubbing,setScrubbing,transformControls,snapEnabled,setSnapEnabled}:{
 session:MonitorSession;suspended?:boolean;projectRevision:number;pendingWrite:boolean;head:number;playing:boolean;setHead:(ticks:number)=>void;setPlaying:(value:boolean)=>void;scrubbing:boolean;setScrubbing:(value:boolean)=>void;transformControls?:TransformControls;snapEnabled:boolean;setSnapEnabled:(v:boolean)=>void;
}){
 const {width,height,total,fps_num,fps_den}=session.layout!;
 const step=Math.round(TICKS*fps_den/fps_num);
 const position=framePosition(head,step,total);
 const [clock]=useState(()=>new NativeClock(total,fps_num,fps_den));
 const canvas=useRef<HTMLCanvasElement>(null),current=useRef(session),halted=useRef(false);
 const activeRevision=useRef(session.revision),suspendedRef=useRef(suspended);
 const [confirmedRevision,setConfirmedRevision]=useState<number|null>(null),[transformLatency,setTransformLatency]=useState<number|null>(null);
 const recordLatency=useCallback((ms:number)=>setTransformLatency(Math.round(ms*10)/10),[]);
 const gestureActive=useRef(false),gestureQueue=useRef<GestureQueue<{session:MonitorSession;position:number;clip:string;value:Transform},import('@/api/studio').NativeFrame>|null>(null);
 const [gestureBusy,setGestureBusy]=useState(false),[gestureError,setGestureError]=useState('');
 const [shown,setShown]=useState<number|null>(null),[error,setError]=useState(''),[stats,setStats]=useState({count:0,skipped:0,fps:0});
 const [timing,setTiming]=useState<{native?:NativeTiming;httpMs:number;paintMs:number}|null>(null);
 const started=useRef(0);
 const measurement=useRef<PlaybackMeasurement|null>(null),reason=useRef<'end'|'pause'|'error'>('pause');
 const [report,setReport]=useState<PlaybackReport|null>(null);
 const [scrubMetrics]=useState(()=>new ScrubMeasurement()),[scrubReport,setScrubReport]=useState<ReturnType<ScrubMeasurement['report']>>(null);
 const previousScrubbing=useRef(false),paintedRef=useRef<number|null>(null);
 const probe=useRef<AbortController|null>(null),draws=useRef(0);
 const committed=useRef({position,scrubbing,playing});
 const [probeRunning,setProbeRunning]=useState(false),[probeReport,setProbeReport]=useState<ScrubProbeReport|null>(null);
 function finishMeasurement(now:number){const run=measurement.current;if(!run)return;measurement.current=null;setReport(run.finish(now,reason.current));}
 const audio=useRef<NativeAudio|null>(null),pcm=useRef<{samples:number}|null>(null);
 const [audioState,setAudioState]=useState<'loading'|'silent'|'ready'|'error'>('loading');
 const [audioError,setAudioError]=useState(''),[starting,setStarting]=useState(false),[volume,setVolume]=useState(.18),[muted,setMuted]=useState(false);
 const startToken=useRef(0),mounted=useRef(false),headRef=useRef(position),lag=useRef(0);
 const [maxLag,setMaxLag]=useState(0);
 const audioVolume=useRef(muted?0:volume);
 useLayoutEffect(()=>{
  mounted.current=true;
  return()=>{mounted.current=false;startToken.current++;audio.current?.close();audio.current=null;pcm.current=null;};
 },[]);
 useEffect(()=>{
  if(suspended||pcm.current)return;
  const abort=new AbortController();
  setAudioState('loading');setAudioError('');
  const requested=session;
  void Promise.resolve().then(()=>abort.signal.aborted?null:getNativePCM(requested,{signal:AbortSignal.any([abort.signal,AbortSignal.timeout(60000)])})).then(async data=>{
   if(abort.signal.aborted||!data||suspendedRef.current||current.current.revision!==requested.revision)return;
   const prepared=data.samples?await NativeAudio.prepare(data.pcm,data.samples,audioVolume.current,abort.signal):null;
   if(abort.signal.aborted||!mounted.current||suspendedRef.current||current.current.revision!==requested.revision){prepared?.close();return;}
   audio.current?.close();audio.current=prepared;
   prepared?.volume(audioVolume.current);
   // The final AudioBuffer owns the converted samples; release the raw PCM.
   pcm.current={samples:data.samples};setAudioState(data.samples?'ready':'silent');
  }).catch(e=>{if(!abort.signal.aborted&&!suspendedRef.current&&current.current.revision===requested.revision){setAudioState('error');setAudioError(e instanceof Error?e.message:'Mixage non reçu.');}});
  return()=>abort.abort();
 },[session.id,session.revision,suspended]);
 useLayoutEffect(()=>{audioVolume.current=muted?0:volume;audio.current?.volume(audioVolume.current);},[muted,volume]);
 useLayoutEffect(()=>{
  const revisionChanged=activeRevision.current!==session.revision;
  const resumed=suspendedRef.current&&!suspended;
  current.current=session;activeRevision.current=session.revision;suspendedRef.current=suspended;
  committed.current={position,scrubbing,playing};
  if(revisionChanged||resumed||suspended){
   clock.invalidate();paintedRef.current=null;startToken.current++;setStarting(false);setShown(null);
   scrubMetrics.cancel();audio.current?.stop();
   if(probe.current){probe.current.abort();probe.current=null;setProbeRunning(false);setScrubbing(false);}
   if(revisionChanged||resumed){halted.current=false;setError('');}
  }
  const now=performance.now();
  if(!playing&&headRef.current!==position){startToken.current++;setStarting(false);scrubMetrics.cancel();}
  if(playing||scrubbing)scrubMetrics.cancel();
  else if(previousScrubbing.current&&!probe.current){scrubMetrics.release(position,paintedRef.current,now);setScrubReport(scrubMetrics.report());}
  previousScrubbing.current=scrubbing;
  if(!playing)finishMeasurement(now);
  headRef.current=position;
  if(playing&&!clock.playing){
   try{
    if(pcm.current?.samples){if(!audio.current)throw Error('Sortie audio non initialisée.');audio.current.start(position,fps_num,fps_den);}
    reason.current='pause';measurement.current=new PlaybackMeasurement(position,paintedRef.current===position,now);setReport(null);
    started.current=now;lag.current=0;setMaxLag(0);setStats({count:0,skipped:0,fps:0});
   }catch(e){audio.current?.stop();clock.update(position,false,now);setAudioError(e instanceof Error?e.message:'Démarrage audio impossible.');setPlaying(false);return;}
  }
  if(!playing)audio.current?.stop();
  clock.update(position,playing,now,scrubbing);
 },[clock,position,playing,session,fps_num,fps_den,setPlaying,scrubbing,suspended,setScrubbing]);
 useEffect(()=>{
  let disposed=false,raf=0;
  const abort=new AbortController();
  const image=new ImageData(width,height);
  const queue=new GestureQueue<{session:MonitorSession;position:number;clip:string;value:Transform},import('@/api/studio').NativeFrame>(
   job=>previewNativeFrame(job.session,job.position,job.clip,job.value,{signal:AbortSignal.any([abort.signal,AbortSignal.timeout(25000)])}),
   (frame,job)=>{if(!disposed&&!suspendedRef.current&&current.current.revision===job.session.revision&&headRef.current===job.position){const ctx=canvas.current?.getContext('2d');if(ctx){nativeFrameRGBA(frame,image.data);ctx.putImageData(image,0,0);}}},
   e=>{if(!disposed)setGestureError(e instanceof Error?e.message:'Aperçu natif interrompu.');},
   ()=>{if(!disposed&&!gestureActive.current){setGestureBusy(false);clock.invalidate();}}
  );
  gestureQueue.current=queue;
  async function pump(){
   if(disposed)return;
   let due=false;
   const requestedSession=current.current;
   try{
    if(suspendedRef.current||gestureActive.current||queue.busy){raf=requestAnimationFrame(()=>void pump());return;}
    const audioPos=clock.playing&&pcm.current?.samples?audio.current!.position(fps_num,fps_den,total):undefined;
    const request=halted.current?null:clock.next(performance.now(),audioPos);
    if(request){
     const requestStarted=performance.now();
     const frame=await sampleNativeFrame(requestedSession,request.position,{signal:AbortSignal.any([abort.signal,AbortSignal.timeout(25000)])});
     const received=performance.now();
     if(disposed)return;
     // Le geste courant accepte des images intermédiaires ; pause, inversion,
     // fin du geste et seek discret invalident les anciennes générations.
     if(!suspendedRef.current&&!gestureActive.current&&requestedSession.revision===current.current.revision&&clock.accept(request)){
      const ctx=canvas.current?.getContext('2d');
      if(!ctx)throw Error('Canvas natif indisponible.');
      const drawStarted=performance.now();
      nativeFrameRGBA(frame,image.data);
      ctx.putImageData(image,0,0);
      const drawn=performance.now();
      setTiming({native:frame.timing,httpMs:received-requestStarted,paintMs:drawn-drawStarted});
      paintedRef.current=request.position;draws.current++;
      if(scrubMetrics.painted(request.position,drawn))setScrubReport(scrubMetrics.report());
      setShown(request.position);setConfirmedRevision(requestedSession.revision);
      if(clock.playing)setStats({count:clock.count,skipped:clock.skipped,fps:clock.count*1000/Math.max(1,drawn-started.current)});
      if(clock.playing){
       const audioPosition=pcm.current?.samples&&audio.current?audio.current.position(fps_num,fps_den,total):undefined;
       measurement.current?.record({position:request.position,httpMs:received-requestStarted,paintMs:drawn-drawStarted,audioPosition});
       setHead(request.position*step);
       if(audioPosition!==undefined){
        lag.current=Math.max(lag.current,audioPosition-request.position);
        setMaxLag(lag.current);
       }
      }
     }
    }
    // Ne pas couper la dernière fraction sonore en atteignant la dernière image.
    if(clock.ended&&(!pcm.current?.samples||audio.current?.ended)){
     reason.current='end';finishMeasurement(performance.now());
     audio.current?.stop();
     clock.update(total-1,false,performance.now());
     setPlaying(false);
    }
    due=!suspendedRef.current&&!halted.current&&!!clock.next(performance.now(),clock.playing&&pcm.current?.samples?audio.current!.position(fps_num,fps_den,total):undefined);
   }catch(e){
     if(!disposed&&!suspendedRef.current&&requestedSession.revision===current.current.revision){
      halted.current=true;reason.current='error';finishMeasurement(performance.now());scrubMetrics.cancel();paintedRef.current=null;
      audio.current?.stop();
      clock.update(headRef.current,false,performance.now());
      clock.invalidate();
      setShown(null);
      canvas.current?.getContext('2d')?.clearRect(0,0,width,height);
      setError(e instanceof Error?e.message:'Décodage non confirmé.');
      setPlaying(false);
     }
   }
   if(!disposed){
    // La prochaine demande utilise exclusivement l'horloge active.
    if(due)void pump();
    else raf=requestAnimationFrame(()=>void pump());
   }
  }
  raf=requestAnimationFrame(()=>void pump());
  return()=>{disposed=true;queue.close();gestureQueue.current=null;gestureActive.current=false;cancelAnimationFrame(raf);abort.abort();};
 },[clock,step,width,height,setHead,setPlaying,fps_num,fps_den,total,scrubMetrics]);
 function previewGesture(clip:string,value:Transform){
  if(suspendedRef.current||!current.current.layout?.preview||!gestureQueue.current)return;
  gestureActive.current=true;setGestureBusy(true);setGestureError('');
  gestureQueue.current.push({session:current.current,position:headRef.current,clip,value});
 }
 function finishGesture(){
  if(!gestureActive.current)return;
  gestureActive.current=false;gestureQueue.current?.cancel();
  if(!gestureQueue.current?.busy){setGestureBusy(false);clock.invalidate();}
 }
 useLayoutEffect(()=>{if(suspended||playing||scrubbing)finishGesture();},[suspended,playing,scrubbing,position,projectRevision]);
 function cancelProbe(){
  if(!probe.current||probe.current.signal.aborted)return;
  probe.current.abort();previousScrubbing.current=false;setScrubbing(false);
 }
 useEffect(()=>{
  const visibility=()=>{if(document.hidden)cancelProbe();};
  window.addEventListener('pointerdown',cancelProbe,true);
  window.addEventListener('keydown',cancelProbe,true);
  window.addEventListener('blur',cancelProbe);
  window.addEventListener('pagehide',cancelProbe);
  document.addEventListener('visibilitychange',visibility);
  return()=>{
   window.removeEventListener('pointerdown',cancelProbe,true);
   window.removeEventListener('keydown',cancelProbe,true);
   window.removeEventListener('blur',cancelProbe);
   window.removeEventListener('pagehide',cancelProbe);
   document.removeEventListener('visibilitychange',visibility);
   if(probe.current){probe.current.abort();probe.current=null;setScrubbing(false);}
  };
 },[setScrubbing]);
 async function startProbe(){
  if(suspended||probe.current||playing||starting||scrubbing||halted.current||shown!==position||total<30||document.hidden)return;
  const controller=new AbortController();probe.current=controller;setProbeRunning(true);setProbeReport(null);
  scrubMetrics.cancel();
  const read=():ProbeState=>({...committed.current,painted:paintedRef.current,failed:halted.current,draws:draws.current});
  const result=await runScrubProbe(total,{
   read,move:pos=>{setScrubbing(true);setHead(pos*step);},
   release:pos=>{setHead(pos*step);setScrubbing(false);},
   now:()=>performance.now(),wait:ms=>new Promise(resolve=>window.setTimeout(resolve,ms)),
   cancelled:()=>controller.signal.aborted||!mounted.current||document.hidden
  });
  if(probe.current!==controller||!mounted.current)return;
  probe.current=null;previousScrubbing.current=false;
  if(!controller.signal.aborted)setScrubbing(false);
  setProbeReport(result);setProbeRunning(false);
 }
 function pause(){
  finishMeasurement(performance.now());
  startToken.current++;
  setStarting(false);
  audio.current?.stop();
  clock.update(headRef.current,false,performance.now());
  setPlaying(false);
 }
 function seek(pos:number){
  // En glissement déjà en pause, ne pas réinitialiser la génération à chaque mouvement.
  if(playing||starting||!scrubbing)pause();
  setHead(Math.max(0,Math.min(total-1,pos))*step);
 }
 async function toggle(){
  if(suspended||gestureBusy)return;
  if(playing||starting){pause();return;}
  if((probe.current&&!probe.current.signal.aborted)||halted.current||scrubbing||audioState==='loading'||audioState==='error'||shown!==position)return;
  const token=++startToken.current;
  setAudioError('');
  setStarting(true);
  try{
   const data=pcm.current;
   if(!data)throw Error('Mixage non confirmé.');
   if(data.samples){
    if(!audio.current)throw Error('Mixage audio non préparé.');
    // Appelé directement depuis le geste utilisateur, avant toute autre attente.
    await audio.current.resume();
   }
   if(!mounted.current||token!==startToken.current||document.hidden)return;
   if(position===total-1)setHead(0);
   setPlaying(true);
  }catch(e){
   if(mounted.current&&token===startToken.current)setAudioError(e instanceof Error?e.message:'Lecture audio refusée.');
  }finally{if(mounted.current&&token===startToken.current)setStarting(false);}
 }
 useEffect(()=>{
  const visibility=()=>{if(document.hidden)pause();};
  function keyboard(e:KeyboardEvent){
   const el=e.target instanceof Element?e.target:null;
   const interactive=!!el?.closest('input,textarea,select,button,a,summary,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"],[role="spinbutton"],[role="slider"],[role="tab"]');
   const action=transportShortcut(e,interactive||!!document.querySelector('dialog[open],[role="dialog"][aria-modal="true"],[data-clip-gesture="active"],[data-montage-gesture="active"]'));
   if(suspended||!action||e.repeat||(!el||el!==document.body&&el!==document.documentElement&&!el.closest('#main'))||action==='toggle'&&el.closest('[role="button"]'))return;
   e.preventDefault();
   if(action==='pause')pause();
   else if(action==='toggle'||!playing&&!starting)void toggle();
  }
  document.addEventListener('keydown',keyboard);
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('pagehide',pause);
  return()=>{document.removeEventListener('keydown',keyboard);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pagehide',pause);};
 });
 return <div className="hq-studio-native-player grid gap-1" aria-busy={suspended}>
  <div className="hq-studio-viewer relative bg-black flex items-center justify-center overflow-hidden">
   <div className="hq-native-frame"><canvas ref={canvas} width={width} height={height} className="hq-native-frame-image" aria-label="Moniteur MLT natif"/>{transformControls&&!playing&&!starting&&!scrubbing&&!probeRunning&&!error&&<MonitorTransform controls={transformControls} head={position*step} width={width} height={height} editable={!suspended&&shown===position} snapEnabled={snapEnabled} revision={projectRevision} confirmedRevision={!suspended&&shown===position?confirmedRevision:null} pendingWrite={pendingWrite} onLatency={recordLatency} nativePreview={session.layout?.preview===true} onPreview={previewGesture} onPreviewEnd={finishGesture}/>}</div>
   {(suspended||shown===null)&&!error&&<p role="status" className="absolute bottom-2 right-2 rounded bg-black/70 text-xs text-white p-2">{suspended?"Actualisation du montage…":"Décodage de l’image…"}</p>}
  </div>
  {gestureError&&<p role="status" className="text-xs text-destructive">{gestureError}</p>}
  <fieldset disabled={suspended||gestureBusy} className="grid gap-2 min-w-0 border-0 p-0 m-0">
  {transformControls&&<p className="text-xs text-muted-foreground" role="status">{playing?"Transformations : mettre en pause.":shown===null||shown!==position||scrubbing||starting||probeRunning?"Transformations : attendre l’image finale.":error?"Transformations indisponibles.":"Transformations : clique sur un média dans l’image pour le sélectionner et le déplacer."}</p>}
  <div className="hq-studio-transport flex flex-wrap items-center justify-center gap-1" role="group" aria-label="Commandes de lecture native">
   <Button type="button" size="icon-sm" variant="outline" aria-label="Première image" title="Première image" onClick={()=>seek(0)}><SkipBack/></Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Image précédente" title="Image précédente" onClick={()=>seek(position-1)}><StepBack/></Button>
   <Button type="button" size="icon" aria-label={playing?'Pause':'Lire'} title={playing?'Pause':'Lire (Espace)'} disabled={!!error||scrubbing||audioState==='loading'||audioState==='error'||(!playing&&!starting&&shown!==position)} onClick={()=>void toggle()}>{playing?<Pause/>:<Play/>}</Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Image suivante" title="Image suivante" onClick={()=>seek(position+1)}><StepForward/></Button>
   <Button type="button" size="icon-sm" variant="outline" aria-label="Dernière image" title="Dernière image" onClick={()=>seek(total-1)}><SkipForward/></Button>
   <Button type="button" size="sm" variant="outline" onClick={()=>seek(Math.floor(total/2))}>Image médiane</Button>
   {transformControls&&<Button type="button" size="sm" variant={snapEnabled?"default":"outline"} aria-pressed={snapEnabled} title="Accrochage aux bords et au centre (Maj : désactiver pendant le geste)" onClick={()=>setSnapEnabled(!snapEnabled)}>Align.</Button>}
   <span className="text-sm tabular-nums">Image {shown??'—'} / {total-1}</span>
  </div>
  <div className="flex flex-wrap items-center gap-2">
   <Button type="button" variant="outline" size="icon-sm" aria-label={muted?'Réactiver le son':'Couper le son'} disabled={audioState!=='ready'} onClick={()=>setMuted(v=>!v)}>{muted?<VolumeX/>:<Volume2/>}</Button>
   <input type="range" min={0} max={1} step={.01} value={volume} disabled={audioState!=='ready'} aria-label="Volume de préécoute" className="w-24 accent-primary" onChange={e=>setVolume(Number(e.target.value))}/>
   <span className="text-xs text-muted-foreground">{audioState==='loading'?'Chargement du mixage…':audioState==='silent'?'Aucune piste sonore active':audioState==='ready'?'PCM stéréo 48 kHz · horloge audio':'Mixage indisponible'}{starting?' · démarrage…':''}</span>
  </div>
  {audioError&&<p role="alert" className="text-sm text-destructive">{audioError} {audioState==='error'?'Ferme puis prépare le moniteur.':''}</p>}
  <input type="range" min={0} max={total-1} step={1} value={position} aria-label="Position du moniteur natif" className="w-full accent-primary" onPointerDown={e=>{if(e.button===0){pause();setScrubbing(true);}}} onPointerUp={()=>setScrubbing(false)} onPointerCancel={()=>setScrubbing(false)} onLostPointerCapture={()=>setScrubbing(false)} onBlur={()=>setScrubbing(false)} onChange={e=>seek(Number(e.target.value))}/>
  {!playing&&shown!==null&&shown!==position&&!error&&<p role="status" className="text-xs text-muted-foreground">{scrubbing?'Scrub : aperçu intermédiaire':'Position finale en cours de décodage'} · image {shown} / cible {position}.</p>}
  <p className="text-xs text-muted-foreground tabular-nums">{playing?(audioState==='ready'?'Lecture audio/vidéo':'Lecture sans piste sonore'):'Pause'} · tête : {position} · {fps_num}/{fps_den} i/s · {stats.count} images affichées / {stats.skipped} sautées lors de la dernière lecture · {stats.fps.toFixed(1)} i/s effectives.{audioState==='ready'?' · retard vidéo max observé : '+maxLag+' image(s).':''}</p>
  <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Performances du moniteur</summary>
  {transformLatency!==null&&<p className="text-xs text-muted-foreground tabular-nums">Dernière transformation : {transformLatency.toFixed(1)} ms entre relâchement et image native confirmée.</p>}
  {timing&&<p className="text-xs text-muted-foreground tabular-nums">Dernière image : {timing.native?`MLT ${(timing.native.decodeUs/1000).toFixed(1)} ms · IPC ${(timing.native.ipcUs/1000).toFixed(1)} ms · serveur ${(timing.native.serverUs/1000).toFixed(1)} ms · `:''}requête complète {timing.httpMs.toFixed(1)} ms · canvas {timing.paintMs.toFixed(1)} ms.</p>}
  </details>
  <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Mesures de qualification WebView2</summary>
   <div className="grid gap-2 pt-2">
    <p>Dernière lecture terminée et latence de stabilisation après relâchement du scrub. Mesures du canvas et de l’horloge audio de rendu, pas de l’écran ou du haut-parleur physique.</p>
    <textarea aria-label="Rapport de qualification WebView2" readOnly rows={12} className="w-full font-mono border rounded p-2 text-xs" value={JSON.stringify({scope:'canvas calls + audio render clock; not physical output',revision:session.revision,width,height,total_frames:total,fps_num,fps_den,pcm_samples:pcm.current?.samples??null,transform_release_ms:transformLatency,playback:report,scrub_release:scrubReport,scripted_scrub:probeReport},null,2)}/>
    <div className="flex flex-wrap gap-2">
     <Button type="button" size="sm" variant="outline" disabled={probeRunning||playing||starting||scrubbing||!!error||shown!==position||total<30} onClick={()=>void startProbe()}>Mesurer 10 scrubs</Button>
     {probeRunning&&<Button type="button" size="sm" variant="outline" onClick={cancelProbe}>Interrompre</Button>}
     <Button type="button" size="sm" variant="outline" disabled={probeRunning||playing||starting||scrubbing} onClick={()=>{setReport(null);scrubMetrics.reset();setScrubReport(null);setProbeReport(null);}}>Réinitialiser les mesures</Button>
    </div>
    <p role="status">{probeRunning?'Recette en cours : ne pas toucher à la souris ou au clavier.':probeReport?('Recette : '+probeReport.completed+'/10 images finales confirmées · '+(probeReport.status==='ok'?'terminée':probeReport.status==='cancelled'?'interrompue':'échec')+(probeReport.message?' · '+probeReport.message:'')):'Test de scrubbing scripté : déplacements et inversions, sans modifier le montage. Les mesures manuelles restent séparées.'}</p>
   </div>
  </details>
  {error&&<div className="grid gap-2"><p role="alert" className="text-sm text-destructive">{error}</p><Button type="button" variant="outline" onClick={()=>{halted.current=false;clock.invalidate();setError('');}}>Redemander l’image</Button></div>}
  </fieldset>
 </div>;
}
