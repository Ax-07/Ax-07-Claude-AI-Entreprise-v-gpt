import {useEffect,useRef,useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {Button} from '@/components/ui/button';
import {Card,CardContent,CardHeader,CardTitle} from '@/components/ui/card';
import {getNativeMonitor,openNativeMonitor,closeNativeMonitor} from '@/api/studio';
import type {Project} from './model';
import NativePlayback from './NativePlayback';
import type {TransformControls} from './MonitorTransform';
import {serialMonitor,reconcileMonitor,releaseMonitor,retainedSession,type Lease,type LifecyclePort} from './monitor-lifecycle';

const labels={preparing:'Préparation',ready:'Prêt',stopping:'Arrêt en cours',closed:'Fermé',error:'Erreur',stale:'Révision obsolète'};
const port:LifecyclePort={
 status:()=>getNativeMonitor({signal:AbortSignal.timeout(10000)}),
 open:project=>openNativeMonitor(project,true),
 close:session=>closeNativeMonitor(session),
 wait:()=>new Promise(resolve=>window.setTimeout(resolve,250)),
};
export default function NativeMonitor({project,disabled,head,playing,setHead,setPlaying,scrubbing,setScrubbing,transformControls}:{project:Project;disabled:boolean;head:number;playing:boolean;setHead:(ticks:number)=>void;setPlaying:(value:boolean)=>void;scrubbing:boolean;setScrubbing:(value:boolean)=>void;transformControls?:TransformControls}){
 const qc=useQueryClient();
 const q=useQuery({queryKey:['studio','native-monitor'],queryFn:({signal})=>getNativeMonitor({signal:AbortSignal.any([signal,AbortSignal.timeout(10000)])}),retry:false,gcTime:0,refetchInterval:query=>query.state.error?false:query.state.data?.session?.state==='preparing'?50:query.state.data?.busy?1000:5000});
 const [automatic,setAutomatic]=useState(true),[attempt,setAttempt]=useState(0),[working,setWorking]=useState(false),[error,setError]=useState('');
 const [snapEnabled,setSnapEnabled]=useState(true);
 const lease=useRef<Lease>({session:null}),mount=useRef(0),latest=useRef(project);
 const settled=useRef(''),failure=useRef('');
 latest.current=project;
 const hasClips=project.document.tracks.some(t=>t.clips.length>0);
 const status=q.isSuccess?q.data:null,s=status?.session??null;
 const matches=s?.project_id===project.id&&s.revision===project.revision;
 const retained=useRef<import('@/api/studio').MonitorSession|null>(null);
 const ready=!!s&&matches&&s.state==='ready'&&s.active&&!!s.layout&&!disabled&&automatic&&!working&&!error;
 const visible=retainedSession(retained.current,s,project,automatic&&!!status?.enabled&&!error&&!q.isError);
 useEffect(()=>{retained.current=visible;},[visible]);
 useEffect(()=>{if(!ready)setPlaying(false);},[ready,setPlaying]);
 // Le lecteur appartient à la vue native. Une sortie de cette vue libère
 // uniquement sa session connue ; la file attend un éventuel POST en cours.
 useEffect(()=>{
  const generation=++mount.current;
  const held=lease.current;
  return()=>{
   void serialMonitor(async()=>{
    if(mount.current!==generation)return;
    try{await releaseMonitor(port,held);}
    catch(e){console.warn('Libération du moniteur non confirmée',e);}
   });
  };
 },[]);
 useEffect(()=>{
  let cancelled=false;
  const current=()=>!cancelled;
  if(automatic&&disabled&&!project.document.archived){setWorking(false);return;}
  const key=project.id+':'+project.revision+':'+automatic+':'+attempt;
  if(settled.current===key)return;
  if(automatic&&failure.current){setError(failure.current);setWorking(false);return;}
  setWorking(true);setError('');setPlaying(false);
  const desired=latest.current;
  void serialMonitor(async()=>{
   if(!current())return;
   if(automatic&&failure.current)throw Error(failure.current);
   if(!automatic){await releaseMonitor(port,lease.current);}
   else await reconcileMonitor(port,lease.current,desired,current,attempt>0);
   if(current()){
    await qc.cancelQueries({queryKey:['studio','native-monitor'],exact:true});
    const fresh=await port.status();
    if(current()){qc.setQueryData(['studio','native-monitor'],fresh);settled.current=key;}
   }
  }).catch(e=>{failure.current=(e instanceof Error?e.message:'Commande non confirmée.')+' Relis les diagnostics avant de relancer.';if(current())setError(failure.current);})
    .finally(()=>{if(current())setWorking(false);});
  return()=>{cancelled=true;};
 },[project.id,project.revision,project.document.archived,disabled,automatic,attempt,qc,setPlaying]);
 function restart(){failure.current='';settled.current='';setAutomatic(true);setAttempt(v=>v+1);}
 return <Card><CardHeader><CardTitle>Moniteur montage · MLT natif</CardTitle></CardHeader><CardContent className="grid gap-2">
  {visible?<NativePlayback key={visible.id} session={visible} suspended={!ready} projectRevision={project.revision} pendingWrite={disabled} head={head} playing={ready&&playing} setHead={setHead} setPlaying={setPlaying} scrubbing={scrubbing} setScrubbing={setScrubbing} transformControls={transformControls} snapEnabled={snapEnabled} setSnapEnabled={setSnapEnabled}/>:<div className="min-h-48 bg-black rounded-lg flex items-center justify-center"><p role="status" className="text-sm text-white p-3">{!hasClips?'Ajoute un clip pour afficher le montage.':project.document.archived?'Projet archivé.':!automatic?'Moniteur arrêté.':error?'Préparation interrompue.':disabled?'Aperçu suspendu pendant la modification.':status&&!status.enabled?'Moniteur natif indisponible.':working?'Préparation / actualisation du moteur…':matches&&s?.state==='preparing'?'Préparation des médias…':matches&&s?.state==='error'?'Préparation impossible.':'En attente du moteur…'}</p></div>}
  {ready&&<p role="status" className="text-xs text-muted-foreground">Moteur MLT prêt · révision {project.revision}</p>}
  {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
  {q.isError&&<p role="alert">{q.error.message}</p>}
  {matches&&s?.state==='error'&&<p role="alert">{s.message||'Préparation du moteur échouée.'}</p>}
  {status&&!status.enabled&&<p className="text-sm">Lance Command HQ Desktop depuis UCRT64 ou utilise l’aperçu navigateur.</p>}
  {s?.blocked&&<p role="alert">Arrêt non confirmé : ne relance pas le moteur.</p>}
  {(!automatic||error||q.isError||matches&&['error','closed','stale'].includes(s!.state))&&!working&&<Button type="button" variant="outline" disabled={disabled||!!s?.blocked||status?.enabled===false} onClick={restart}>Relancer le moniteur</Button>}
  <details className="text-xs text-muted-foreground">
   <summary className="cursor-pointer">Diagnostics du moteur</summary>
   <div className="grid gap-2 pt-2">
    {s&&<div className="grid gap-1"><p>Session : {s.id.slice(0,8)}</p><p>{labels[s.state]} · révision {s.revision}{!matches?' · autre projet ou révision':''}</p>
     {s.layout&&<p>{s.layout.width} × {s.layout.height} · {s.layout.fps_num}/{s.layout.fps_den} i/s · {s.layout.total} images</p>}
     <p>Image demandée : {s.target??'—'} · Image décodée : {s.delivered??'—'}</p>
     {s.message&&<p>{s.message}</p>}
    </div>}
    <div className="flex flex-wrap gap-2">
     <Button type="button" size="sm" variant="outline" disabled={!automatic} onClick={()=>setAutomatic(false)}>Arrêter le moniteur</Button>
     <Button type="button" size="sm" variant="outline" disabled={working||disabled||!!s?.blocked||status?.enabled===false} onClick={restart}>Préparer / relancer</Button>
     <Button type="button" size="sm" variant="outline" disabled={q.isFetching} onClick={()=>void q.refetch()}>Relire l’état</Button>
    </div>
   </div>
  </details>
 </CardContent></Card>;
}
