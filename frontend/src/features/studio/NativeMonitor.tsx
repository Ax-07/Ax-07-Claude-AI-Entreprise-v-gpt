import {useLayoutEffect,useRef,useState} from 'react';
import {useQuery,useMutation} from '@tanstack/react-query';
import {Button} from '@/components/ui/button';
import {Card,CardContent,CardHeader,CardTitle} from '@/components/ui/card';
import {getNativeMonitor,openNativeMonitor,seekNativeMonitor,closeNativeMonitor,getNativeFrame,nativeFrameRGBA,type MonitorSession} from '@/api/studio';
import type {Project} from './model';

type Command={kind:'open';project:Project}|{kind:'seek';session:MonitorSession;position:number}|{kind:'close';session:MonitorSession};
const labels={preparing:'Préparation',ready:'Prêt',stopping:'Arrêt en cours',closed:'Fermé',error:'Erreur',stale:'Révision obsolète'};
function NativePicture({session}:{session:MonitorSession}){
 const canvas=useRef<HTMLCanvasElement>(null);
 const [drawError,setDrawError]=useState('');
 const image=useQuery({queryKey:['studio-native-frame',session.id,session.revision,session.frame_serial],queryFn:({signal})=>getNativeFrame(session,{signal}),retry:false,staleTime:Infinity,gcTime:0,refetchOnWindowFocus:false,refetchOnReconnect:false});
 const data=image.data;
 useLayoutEffect(()=>{
  if(!data||!canvas.current)return;
  try{
   const ctx=canvas.current.getContext('2d');
   if(!ctx)throw Error('Canvas indisponible.');
   ctx.putImageData(new ImageData(nativeFrameRGBA(data),data.width,data.height),0,0);
   setDrawError('');
  }catch{setDrawError('Affichage de l’image native impossible.');}
 },[data]);
 return <>
  <div className="relative min-h-48 bg-black rounded-lg flex items-center justify-center overflow-hidden">
   {data&&<canvas ref={canvas} width={data.width} height={data.height} className={drawError?'hidden':'max-w-full max-h-80 object-contain'} aria-label={'Image MLT '+session.delivered}/>}
   {image.isPending&&<p role="status" className="text-sm text-white p-3">Réception de l’image MLT…</p>}
   {(image.isError||drawError)&&<p role="alert" className="text-sm text-white p-3">{drawError||image.error?.message}</p>}
  </div>
  {data&&!drawError&&<p className="text-xs text-muted-foreground" role="status">Image MLT {session.delivered} · décodage #{session.frame_serial} · {data.width} × {data.height} · RGB</p>}
 </>;
}

export default function NativeMonitor({project,disabled,onPrepare}:{project:Project;disabled:boolean;onPrepare:()=>void}){
 const q=useQuery({queryKey:['studio','native-monitor'],queryFn:({signal})=>getNativeMonitor({signal}),retry:false,gcTime:0,refetchInterval:query=>query.state.error?false:query.state.data?.busy?1000:5000});
 const [error,setError]=useState(''),[commandPending,setCommandPending]=useState(false);
 const lock=useRef(false);
 const m=useMutation({retry:false,networkMode:'always',gcTime:0,mutationFn:(c:Command)=>c.kind==='open'?openNativeMonitor(c.project,true):c.kind==='seek'?seekNativeMonitor(c.session,c.position):closeNativeMonitor(c.session)});
 const status=q.isSuccess?q.data:null,s=status?.session??null;
 const matches=s?.project_id===project.id&&s.revision===project.revision;
 const ready=!!s&&matches&&s.state==='ready'&&!!s.layout&&!disabled&&!commandPending&&!m.isPending;
 async function execute(c:Command){
  if(lock.current)return;
  lock.current=true;setCommandPending(true);setError('');
  if(c.kind==='open')onPrepare();
  try{await m.mutateAsync(c);}
  catch(e){setError((e instanceof Error?e.message:'Commande non confirmée.')+' Relis l’état avant toute nouvelle demande.');}
  finally{try{await q.refetch();}finally{lock.current=false;setCommandPending(false);}}
 }
 const show=!!s&&matches&&s.state==='ready'&&s.active&&s.delivered!==null&&s.frame_serial!==null&&!disabled&&!commandPending;
 return <Card><CardHeader><CardTitle>Moniteur montage · MLT natif</CardTitle></CardHeader><CardContent className="grid gap-2">
  <p className="text-sm text-muted-foreground">Images RGB du moteur MLT, révision enregistrée. Aperçu image par image, sans lecture continue ni son.</p>
  {show&&s?<NativePicture key={s.id+':'+s.frame_serial} session={s}/>:<div className="min-h-48 bg-black rounded-lg flex items-center justify-center"><p className="text-sm text-white p-3">{disabled?'Aperçu suspendu pendant la modification.':commandPending?'Commande native en cours…':s?.state==='preparing'?'Préparation des médias…':s?.state==='ready'&&matches?'Demande une image pour afficher le rendu MLT.':'Prépare le moniteur natif.'}</p></div>}
  {q.isPending&&<p role="status">Vérification du moteur…</p>}{q.isError&&<p role="alert">{q.error.message}</p>}
  {status&&!status.enabled&&<p>Moniteur indisponible dans ce serveur. Utilise l’onglet Aperçu navigateur ou démarre Command HQ Desktop depuis UCRT64.</p>}
  {s&&<div className="grid gap-1 text-sm"><p role="status">{labels[s.state]} · révision {s.revision}{!matches?' · autre projet ou révision':''}</p>
   {s.layout&&<p>{s.layout.width} × {s.layout.height} · {s.layout.fps_num}/{s.layout.fps_den} i/s · {s.layout.total} images</p>}
   <p>Image demandée : {s.target??'—'} · Image décodée : {s.delivered??'—'}</p>
   {s.message&&<p>{s.message}</p>}{s.blocked&&<p role="alert">Arrêt non confirmé : ne relance pas le moteur.</p>}
  </div>}
  {status?.busy&&!s&&<p>Une ancienne session libère ses ressources ou son arrêt reste non confirmé.</p>}
  <div className="flex flex-wrap gap-2">
   <Button type="button" disabled={!status?.enabled||status.busy||disabled||commandPending||m.isPending} onClick={()=>void execute({kind:'open',project})}>Préparer le moniteur natif</Button>
   {s?.layout&&[0,Math.floor(s.layout.total/2),s.layout.total-1].map((pos,i)=><Button type="button" key={i} variant="outline" disabled={!ready} onClick={()=>void execute({kind:'seek',session:s,position:pos})}>{['Première image','Image médiane','Dernière image'][i]}</Button>)}
   {s&&s.active&&<Button type="button" variant="outline" disabled={commandPending||m.isPending} onClick={()=>void execute({kind:'close',session:s})}>Fermer le moniteur</Button>}
   <Button type="button" variant="outline" disabled={commandPending||m.isPending||q.isFetching} onClick={()=>void q.refetch()}>Relire l’état</Button>
  </div>
  {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 </CardContent></Card>;
}
