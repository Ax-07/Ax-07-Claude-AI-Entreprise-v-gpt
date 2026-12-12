import type {MonitorSession,MonitorStatus} from '../../api/studio.ts';
import type {Project} from './model.ts';

export type LifecyclePort={
 status:()=>Promise<MonitorStatus>;
 open:(project:Project)=>Promise<MonitorStatus>;
 close:(session:MonitorSession)=>Promise<MonitorStatus>;
 wait:()=>Promise<void>;
};
export type Lease={session:MonitorSession|null};
export type LifecycleResult='ready'|'cancelled'|'unavailable'|'empty';
export type MonitorAction='unavailable'|'blocked'|'adopt'|'close'|'wait'|'open'|'error';
export function monitorAction(status:MonitorStatus,project:Project,retry=false):MonitorAction{
 if(!status.enabled)return 'unavailable';
 const s=status.session;
 if(s?.blocked)return 'blocked';
 const same=s?.project_id===project.id&&s.revision===project.revision;
 if(same&&s&&(s.state==='preparing'||s.state==='ready')&&s.active)return 'adopt';
 if(status.busy){
  if(s?.active&&!same&&s.state!=='stale'&&s.state!=='stopping')return 'close';
  return 'wait';
 }
 if(same&&s?.state==='error'&&!retry)return 'error';
 return 'open';
}
let tail:Promise<unknown>=Promise.resolve();
/** Sérialisation commune aux montages, y compris les démontages StrictMode. */
export function serialMonitor<T>(task:()=>Promise<T>):Promise<T>{
 const next=tail.then(task,task);
 tail=next.catch(()=>{});
 return next;
}
export async function releaseMonitor(port:LifecyclePort,lease:Lease){
 const held=lease.session;
 if(!held)return;
 const status=await port.status();
 const s=status.session;
 if(s?.id===held.id&&s.project_id===held.project_id){
  if(s.blocked)throw Error('Arrêt du moteur non confirmé.');
  if(s.active&&s.state!=='stopping'&&s.state!=='stale')await port.close(s);
 }
 lease.session=null;
}
export async function reconcileMonitor(port:LifecyclePort,lease:Lease,project:Project,current:()=>boolean,retry=false):Promise<LifecycleResult>{
 if(!current())return 'cancelled';
 if(project.document.archived||!project.document.tracks.some(t=>t.clips.length)){
  await releaseMonitor(port,lease);
  return 'empty';
 }
 const deadline=Date.now()+45000;
 let closed:string|null=null;
 while(current()){
  if(Date.now()>=deadline)throw Error('Libération du moteur non confirmée dans le délai.');
  const status=await port.status();
  if(!current())return 'cancelled';
  const action=monitorAction(status,project,retry);
  const s=status.session;
  if(action==='unavailable')return 'unavailable';
  if(action==='blocked')throw Error('Arrêt du moteur non confirmé.');
  if(action==='error')throw Error(s?.message||'Préparation du moteur échouée.');
  if(action==='adopt'){lease.session=s;return 'ready';}
  if(action==='open'){
   // Ne jamais rejouer un POST incertain. Même si la vue disparaît pendant
   // le POST, enregistrer la réponse pour que la libération puisse suivre.
   const opened=await port.open(project);
   if(!opened.session)throw Error('Session ouverte non confirmée.');
   lease.session=opened.session;
   return current()?'ready':'cancelled';
  }
  if(action==='close'&&s&&closed!==s.id){
   await port.close(s);closed=s.id;
  }
  await port.wait();
 }
 return 'cancelled';
}

/** A session ID identifies the immutable media/audio/layout lifetime, not a revision. */
export function retainedSession(previous:MonitorSession|null,next:MonitorSession|null,project:Project,enabled:boolean):MonitorSession|null{
 if(!enabled||project.document.archived||!project.document.tracks.some(t=>t.clips.length)||!next||!next.active||next.blocked||next.project_id!==project.id||!['ready','preparing'].includes(next.state))return null;
 if(next.state==='ready'&&next.revision===project.revision&&next.layout)return next;
 return previous?.id===next.id&&previous.project_id===project.id&&previous.layout?previous:null;
}
