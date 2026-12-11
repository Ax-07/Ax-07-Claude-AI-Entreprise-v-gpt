import {useRef,useState} from 'react';
import {useQuery,useMutation} from '@tanstack/react-query';
import {Button} from '@/components/ui/button';
import {Card,CardContent,CardHeader,CardTitle} from '@/components/ui/card';
import {getNativeMonitor,openNativeMonitor,seekNativeMonitor,closeNativeMonitor,type MonitorSession} from '@/api/studio';
import type {Project} from './model';

type Command={kind:'open';project:Project}|{kind:'seek';session:MonitorSession;position:number}|{kind:'close';session:MonitorSession};
const labels={preparing:'Préparation',ready:'Prêt',stopping:'Arrêt en cours',closed:'Fermé',error:'Erreur',stale:'Révision obsolète'};
export default function NativeMonitor({project,disabled,onPrepare}:{project:Project;disabled:boolean;onPrepare:()=>void}){
 const q=useQuery({queryKey:['studio','native-monitor'],queryFn:({signal})=>getNativeMonitor({signal}),retry:false,gcTime:0,refetchInterval:query=>query.state.error?false:query.state.data?.busy?1000:5000});
 const [error,setError]=useState('');
 const lock=useRef(false);
 const m=useMutation({retry:false,networkMode:'always',gcTime:0,mutationFn:(c:Command)=>c.kind==='open'?openNativeMonitor(c.project,true):c.kind==='seek'?seekNativeMonitor(c.session,c.position):closeNativeMonitor(c.session)});
 const status=q.isSuccess?q.data:null,s=status?.session??null;
 const matches=s?.project_id===project.id&&s.revision===project.revision;
 const ready=!!s&&matches&&s.state==='ready'&&!!s.layout&&!disabled&&!m.isPending;
 async function execute(c:Command){
  if(lock.current)return;
  lock.current=true;setError('');
  if(c.kind==='open')onPrepare();
  try{await m.mutateAsync(c);}
  catch(e){setError((e instanceof Error?e.message:'Commande non confirmée.')+' Relis l’état avant toute nouvelle demande.');}
  finally{await q.refetch();lock.current=false;}
 }
 if(status&&!status.enabled&&!status.busy)return null;
 return <Card><CardHeader><CardTitle>Moteur natif MLT · diagnostic</CardTitle></CardHeader><CardContent className="grid gap-2">
  <p className="text-sm text-muted-foreground">Session de décodage de la révision enregistrée. Ce lot vérifie le moteur et les numéros d’images, sans afficher les pixels ni jouer le son.</p>
  {q.isPending&&<p role="status">Vérification du moteur…</p>}{q.isError&&<p role="alert">{q.error.message}</p>}
  {status&&!status.enabled&&<p>Moniteur indisponible.</p>}
  {s&&<div className="grid gap-1 text-sm"><p role="status">{labels[s.state]} · révision {s.revision}{!matches?' · autre projet ou révision':''}</p>
   {s.layout&&<p>{s.layout.width} × {s.layout.height} · {s.layout.fps_num}/{s.layout.fps_den} i/s · {s.layout.total} images</p>}
   <p>Image demandée : {s.target??'—'} · Image décodée : {s.delivered??'—'}</p>
   {s.message&&<p>{s.message}</p>}{s.blocked&&<p role="alert">Arrêt non confirmé : ne relance pas le moteur.</p>}
  </div>}
  {status?.busy&&!s&&<p>Une ancienne session libère ses ressources ou son arrêt reste non confirmé.</p>}
  <div className="flex flex-wrap gap-2">
   <Button type="button" disabled={!status?.enabled||status.busy||disabled||m.isPending} onClick={()=>void execute({kind:'open',project})}>Préparer le moniteur natif</Button>
   {s?.layout&&[0,Math.floor(s.layout.total/2),s.layout.total-1].map((pos,i)=><Button type="button" key={i} variant="outline" disabled={!ready} onClick={()=>void execute({kind:'seek',session:s,position:pos})}>{['Première image','Image médiane','Dernière image'][i]}</Button>)}
   {s&&s.active&&<Button type="button" variant="outline" disabled={m.isPending} onClick={()=>void execute({kind:'close',session:s})}>Fermer le moniteur</Button>}
   <Button type="button" variant="outline" disabled={m.isPending||q.isFetching} onClick={()=>void q.refetch()}>Relire l’état</Button>
  </div>
  {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 </CardContent></Card>;
}
