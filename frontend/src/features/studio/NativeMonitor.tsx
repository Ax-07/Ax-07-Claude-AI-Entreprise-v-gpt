import {useEffect,useRef,useState} from 'react';
import {useQuery,useMutation} from '@tanstack/react-query';
import {Button} from '@/components/ui/button';
import {Card,CardContent,CardHeader,CardTitle} from '@/components/ui/card';
import {getNativeMonitor,openNativeMonitor,closeNativeMonitor,type MonitorSession} from '@/api/studio';
import type {Project} from './model';
import NativePlayback from './NativePlayback';
import {refreshTarget,refreshDecision,type ConfirmedEdit,type RefreshTarget,type ObservedSession} from './monitor-refresh';

type Command={kind:'open';project:Project}|{kind:'close';session:MonitorSession};
const labels={preparing:'Préparation',ready:'Prêt',stopping:'Arrêt en cours',closed:'Fermé',error:'Erreur',stale:'Révision obsolète'};
export default function NativeMonitor({project,disabled,head,playing,setHead,setPlaying,scrubbing,setScrubbing,confirmedEdit}:{project:Project;disabled:boolean;head:number;playing:boolean;setHead:(ticks:number)=>void;setPlaying:(value:boolean)=>void;scrubbing:boolean;setScrubbing:(value:boolean)=>void;confirmedEdit:ConfirmedEdit|null}){
 const q=useQuery({queryKey:['studio','native-monitor'],queryFn:({signal})=>getNativeMonitor({signal}),retry:false,gcTime:0,refetchInterval:query=>query.state.error?false:query.state.data?.busy?1000:5000});
 const [error,setError]=useState(''),[commandPending,setCommandPending]=useState(false);
 const lock=useRef(false);
 const observed=useRef<ObservedSession|null>(null),consumed=useRef<ConfirmedEdit|null>(confirmedEdit),closedId=useRef<string|null>(null);
 const [refresh,setRefresh]=useState<RefreshTarget|null>(null);
 const m=useMutation({retry:false,networkMode:'always',gcTime:0,mutationFn:(c:Command)=>c.kind==='open'?openNativeMonitor(c.project,true):closeNativeMonitor(c.session)});
 const status=q.isSuccess?q.data:null,s=status?.session??null;
 const matches=s?.project_id===project.id&&s.revision===project.revision;
 const ready=!!s&&matches&&s.state==='ready'&&s.active&&!!s.layout&&!disabled&&!commandPending&&!m.isPending;
 useEffect(()=>{if(!ready)setPlaying(false);},[ready,setPlaying]);
 async function execute(c:Command){
  if(lock.current)return;
  lock.current=true;setCommandPending(true);setError('');
  if(c.kind==='close'){closedId.current=c.session.id;observed.current=null;setRefresh(null);}
  setPlaying(false);
  try{await m.mutateAsync(c);}
  catch(e){setError((e instanceof Error?e.message:'Commande non confirmée.')+' Relis l’état avant toute nouvelle demande.');}
  finally{try{await q.refetch();}finally{lock.current=false;setCommandPending(false);}}
 }
 // Armer uniquement après une écriture locale confirmée, avec un lecteur
 // précédemment prêt sur cette même révision. Aucun réessai après échec.
 useEffect(()=>{
  if(!confirmedEdit||confirmedEdit===consumed.current||disabled||project.revision!==confirmedEdit.to||project.id!==confirmedEdit.projectId)return;
  consumed.current=confirmedEdit;
  const target=refreshTarget(confirmedEdit,observed.current);
  observed.current=null;
  setRefresh(target);
  if(target){setPlaying(false);setError('');void q.refetch();}
 },[confirmedEdit,disabled,project.id,project.revision,setPlaying,q.refetch]);
 useEffect(()=>{
  if(matches&&s?.state==='ready'&&s.active&&!s.blocked&&s.id!==closedId.current)observed.current={id:s.id,project_id:s.project_id,revision:s.revision};
 },[matches,s]);
 useEffect(()=>{
  if(!refresh)return;
  const timeout=window.setTimeout(()=>{
   setRefresh(null);setError('Actualisation non confirmée dans le délai. Relis l’état avant de préparer le moniteur.');
  },45000);
  return()=>window.clearTimeout(timeout);
 },[refresh]);
 useEffect(()=>{
  if(!refresh||commandPending||lock.current)return;
  if(q.isError){setRefresh(null);setError('Actualisation interrompue : relis l’état du moteur.');return;}
  if(q.isFetching)return;
  const action=refreshDecision(refresh,status,project.id,project.revision,disabled);
  if(action==='wait')return;
  setRefresh(null);
  if(action==='open')void execute({kind:'open',project});
  else if(action==='stop')setError('Actualisation interrompue : session ou révision modifiée. Relis l’état du moteur.');
 });
 return <Card><CardHeader><CardTitle>Moniteur montage · MLT natif</CardTitle></CardHeader><CardContent className="grid gap-2">
  <p className="text-sm text-muted-foreground">Lecture native RGB et mixage PCM de la révision enregistrée. Horloge audio si piste sonore active.</p>
  {ready&&s?<NativePlayback key={s.id+':'+s.revision} session={s} head={head} playing={playing} setHead={setHead} setPlaying={setPlaying} scrubbing={scrubbing} setScrubbing={setScrubbing}/>:<div className="min-h-48 bg-black rounded-lg flex items-center justify-center"><p className="text-sm text-white p-3">{disabled?'Aperçu suspendu pendant la modification.':commandPending?'Commande native en cours…':refresh?'Actualisation vers la révision '+refresh.to+'…':s?.state==='preparing'?'Préparation des médias…':s?.state==='ready'&&matches?'Demande une image pour afficher le rendu MLT.':'Prépare le moniteur natif.'}</p></div>}
  {refresh&&<p role="status" className="text-sm">Actualisation automatique · révision {refresh.to} · attente de la libération de l’ancien moteur.</p>}
  {q.isPending&&<p role="status">Vérification du moteur…</p>}{q.isError&&<p role="alert">{q.error.message}</p>}
  {status&&!status.enabled&&<p>Moniteur indisponible dans ce serveur. Utilise l’onglet Aperçu navigateur ou démarre Command HQ Desktop depuis UCRT64.</p>}
  {s&&<div className="grid gap-1 text-sm"><p role="status">{labels[s.state]} · révision {s.revision}{!matches?' · autre projet ou révision':''}</p>
   {s.layout&&<p>{s.layout.width} × {s.layout.height} · {s.layout.fps_num}/{s.layout.fps_den} i/s · {s.layout.total} images</p>}
   <p>Image demandée : {s.target??'—'} · Image décodée : {s.delivered??'—'}</p>
   {s.message&&<p>{s.message}</p>}{s.blocked&&<p role="alert">Arrêt non confirmé : ne relance pas le moteur.</p>}
  </div>}
  {status?.busy&&!s&&<p>Une ancienne session libère ses ressources ou son arrêt reste non confirmé.</p>}
  <div className="flex flex-wrap gap-2">
   <Button type="button" disabled={!status?.enabled||status.busy||disabled||!!refresh||commandPending||m.isPending} onClick={()=>void execute({kind:'open',project})}>Préparer le moniteur natif</Button>
   {refresh&&<Button type="button" variant="outline" onClick={()=>setRefresh(null)}>Annuler l’actualisation</Button>}
   {s&&s.active&&<Button type="button" variant="outline" disabled={commandPending||m.isPending} onClick={()=>void execute({kind:'close',session:s})}>Fermer le moniteur</Button>}
   <Button type="button" variant="outline" disabled={commandPending||m.isPending||q.isFetching} onClick={()=>void q.refetch()}>Relire l’état</Button>
  </div>
  {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 </CardContent></Card>;
}
