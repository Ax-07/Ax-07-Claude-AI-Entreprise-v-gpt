import {ConfirmationDialog} from '@/components/ui/confirmation-dialog';
import {useRef,useState} from 'react';
import {useQuery,useMutation} from '@tanstack/react-query';
import {Button} from '@/components/ui/button';
import {Card,CardContent} from '@/components/ui/card';
import {getNativeLaunch,launchNative} from '@/api/studio';
import type {Project} from './model';

export default function NativeLaunch({project,disabled,onLaunch}:{project:Project;disabled:boolean;onLaunch:()=>void}){
 const cap=useQuery({queryKey:['studio','native-launch'],queryFn:({signal})=>getNativeLaunch({signal}),retry:false,refetchInterval:5000});
 const [revision,setRevision]=useState<number|null>(null),[message,setMessage]=useState(''),[error,setError]=useState('');
 const lock=useRef(false);
 const mutation=useMutation({mutationKey:['studio-write'],retry:false,networkMode:'always',gcTime:0,
   mutationFn:(p:Project)=>launchNative(p,true)});
 const available=cap.isSuccess&&cap.data.enabled&&!cap.data.busy;
 const busy=mutation.isPending;
 async function confirm(){
  if(disabled||busy||lock.current||!available||revision!==project.revision)return;
  lock.current=true;setError('');setMessage('');onLaunch();
  try{
   const r=await mutation.mutateAsync(project);
   setMessage('Processus Studio natif démarré pour la révision '+r.revision+'. Vérifie la fenêtre Windows. Relis le projet dans React après toute modification native.');
  }catch(e){setError((e instanceof Error?e.message:'Lancement non confirmé.')+' Vérifie les fenêtres ouvertes avant de réessayer.');}
  finally{setRevision(null);await cap.refetch();lock.current=false;}
 }
 return <Card><CardContent className="grid gap-2 pt-4">
  <div className="flex flex-wrap items-center gap-2"><Button type="button" disabled={disabled||busy||!available||revision!==null} onClick={()=>{setRevision(project.revision);setError('');setMessage('');}}>Ouvrir dans le Studio natif</Button>
   <span className="text-sm text-muted-foreground">{cap.isPending?'Vérification du lanceur…':cap.isError?'Lanceur indisponible.':cap.data.busy?'Un Studio lancé depuis React est déjà ouvert.':!cap.data.enabled?'Requiert le serveur Windows démarré avec --studio-natif et PySide6.':'Ouverture locale du projet enregistré.'}</span>
  </div>
  {revision!==null&&<ConfirmationDialog title="Ouvrir dans le Studio natif" busy={busy} onCancel={()=>setRevision(null)}><p className="text-sm">Ouvrir la révision {revision} sur ce PC ? Le Studio natif utilisera la même session propriétaire que React. Les sauvegardes restent explicites et contrôlées par révision.</p>
   {revision!==project.revision&&<p role="alert">La révision a changé. Annule et relance.</p>}
   <div className="flex gap-2"><Button type="button" disabled={disabled||busy||!available||revision!==project.revision} onClick={()=>void confirm()}>Confirmer l’ouverture</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>setRevision(null)}>Annuler</Button></div></ConfirmationDialog>}
  {message&&<p role="status" className="text-sm">{message}</p>}{error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 </CardContent></Card>;
}
